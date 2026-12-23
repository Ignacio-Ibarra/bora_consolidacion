"""Prueba de punta a punta con una empresa REAL. Gasta tokens y pega contra el BORA.

    uv sync --group orquestacion
    uv run python scripts/smoke_test.py --nombre "FRIDENS S.R.L."            # busca por nombre
    uv run python scripts/smoke_test.py --cuit 30123456789 --id-aviso A77344 # por CUIT; id_aviso resuelve homónimos
    uv run python scripts/smoke_test.py --nombre "..." --a-fecha 2018-01-01 --rehacer

Pasos: bora_historia (timeline) -> clasificar por rubro -> bora_extractor (textos, con caché) -> router de bora_historia (tipo de cada aviso)
-> bora_parser (`parse_document(doc_type=...)`, una vez por aviso: lo ya parseado se lee de disco) -> traductor -> reductor.
Todo queda en `data/<empresa>/smoke/`: `parseados/<aviso>.json` (con modelo y versión del prompt), `tipos.txt`, `avisos.txt`, `registro.json` y
`vista.txt` (estado, advertencias y línea de tiempo).
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))      # para importar `orquestacion` al correr el script

from bora_historia import doc_type_para_parser                         # noqa: E402
from bora_parser.preprocessing.nro_aviso import extraer_citas          # noqa: E402

from orquestacion import config, extraccion, historia, textos       # noqa: E402
from consolidacion.reductor import ficha, linea_de_tiempo, reproducir  # noqa: E402
from consolidacion.rectificaciones import nro_normalizado             # noqa: E402
from consolidacion.traductor import consolidar                       # noqa: E402


def corregido_por(rect: dict, parseados: dict[str, dict]) -> str | None:
    """Qué aviso corrige una rectificación, para elegir la forma de `cambios`: el rubro del aviso corregido si es una constitución, o "modificacion".
    Se lo busca por los números que cita el texto (`parseados`: aviso -> {nro, rubro, doc_type}); sin cita que resuelva, None."""
    for cita in extraer_citas(rect["texto"]):
        for p in parseados.values():
            if p["nro"] == cita:
                return p["rubro"] if p["doc_type"] == "constitucion" else "modificacion"
    return None


def leer_aviso(a: dict, resultado: dict) -> str:
    """El aviso (texto crudo) y, debajo, lo que se extrajo de él, en líneas legibles."""
    def p(x):
        d = " · ".join(v for v in (f"DNI {x['dni']}" if x.get("dni") else "", f"CUIT {x['cuit']}" if x.get("cuit") else "",
                                  f"real: {x['personal_address']}" if x.get("personal_address") else "",
                                  f"especial: {x['special_address']}" if x.get("special_address") else "") if v)
        return x["name"] + (f" ({d})" if d else "")
    L = [f"########## {a['id']}  publicado {a['fecha']}  {a['rubro']}", a["texto"], "", "--- EXTRAIDO"]
    for i, ac in enumerate(resultado.get("actos") or [], 1):
        L.append(f"acto {i}: fecha {ac.get('fecha')}  ({ac.get('organo') or 'órgano no dicho'})" + ("  [DIRECTORIO COMPLETO]" if ac.get("directorio_completo") else ""))
        for d in ac.get("designaciones") or []:
            car = d.get("caracter") if d.get("caracter") and d["caracter"] not in (d.get("cargo") or "").lower() else None
            L.append(f"   designa {d.get('cargo')}{' ' + car if car else ''}: {p(d['persona'])}")
        for c in ac.get("ceses") or []:
            L.append(f"   cesa {c.get('cargo') or '(cargo no dicho)'}: {p(c['persona'])}  [{c.get('motivo')}]")
        for c in ac.get("cesiones") or []:
            ced = ", ".join(f"{p(x['persona'])} {x.get('cantidad') or ''}".strip() for x in c.get("cedentes") or [])
            rec = ", ".join(f"{p(x['persona'])} {x.get('cantidad') or ''}".strip() for x in c.get("cesionarios") or [])
            L.append(f"   cesión: {ced}  ->  {rec}  (total {c.get('cantidad_total')})")
        if ac.get("composicion_declarada"):
            L.append("   composición declarada: " + ", ".join(f"{p(x['persona'])} {x.get('cantidad') or ''}".strip() for x in ac["composicion_declarada"]))
        for k in ("capital", "sede", "plazo", "cierre_ejercicio", "sindicatura", "denominacion_cambio", "transformacion", "jurisdiccion", "subsanacion"):
            if ac.get(k):
                L.append(f"   {k}: {ac[k]}")
        if ac.get("objeto"):
            L.append(f"   objeto: {ac['objeto']['objeto_nuevo'][:200]}")
    if not resultado.get("actos"):
        L.append("(ningún acto)")
    return "\n".join(L)


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--nombre")
    ap.add_argument("--cuit")
    ap.add_argument("--id-aviso", dest="id_aviso")
    ap.add_argument("--a-fecha", dest="a_fecha", help="además, el estado a esa fecha (YYYY-MM-DD)")
    ap.add_argument("--rehacer", action="store_true", help="vuelve a llamar al LLM aunque ya esté parseado")
    a = ap.parse_args()
    if not (a.nombre or a.cuit):
        ap.error("Pasá --nombre o --cuit.")

    print("== 1. bora_historia")
    emp = historia.buscar_empresa(cuit=a.cuit, nombre=a.nombre, id_aviso=a.id_aviso)
    entran, registro = historia.clasificar(emp.avisos)
    print(f"{emp.razon_social} ({emp.tipo}): {len(emp.avisos)} avisos; {len(entran)} entran, {len(registro)} quedan en registro")
    for r in registro:
        print(f"   registro: {r['id']} {r['fecha']} {r['rubro']} · {r['motivo']}")
    carpeta = textos.carpeta_empresa(emp.razon_social) / "smoke"
    parseados_dir = carpeta / "parseados"
    carpeta.mkdir(parents=True, exist_ok=True)

    print("== 2. textos (bora_extractor)")
    con_texto = [x for x in textos.bajar(entran, carpeta.parent) if x.get("texto")]
    sin = [x["id"] for x in entran if x["id"] not in {y["id"] for y in con_texto}]
    if sin:
        print("   sin texto:", sin)

    print("== 3. tipo de cada aviso (router de bora_historia)")
    def tiene_domicilio(x):
        return lambda: bool(extraccion.extraer(x, emp.razon_social, "constitucion", parseados_dir, a.rehacer)["resultado"].get("company_address"))
    consts, modifs, rects, lineas = [], [], [], []
    for x in sorted(con_texto, key=lambda x: (x["fecha"], x["id"])):
        t = historia.tipo_de_aviso(x, emp.avisos, x["texto"], tiene_domicilio(x))
        dt = doc_type_para_parser(t.tipo)
        lineas.append(f"{x['id']} {x['fecha']} {x['rubro']} -> {t.tipo.value} ({t.fuente.value if t.fuente else '-'}) parsea como {dt}: {t.motivo}")
        if dt == "constitucion":
            consts.append(x)
        elif dt == "rectificacion":
            rects.append(x)
        elif dt:
            modifs.append(x)
    (carpeta / "tipos.txt").write_text("\n".join(lineas), encoding="utf-8")
    print("\n".join("   " + l for l in lineas))
    print(f"   {len(consts)} constitución(es), {len(modifs)} modificación(es), {len(rects)} rectificación(es) o complemento(s)")
    if len(consts) > 1:
        print("   OJO: hay más de una constitución (¿republicada?); se usa la última publicada.")

    print("== 4. parseo (bora_parser; lo ya parseado no se repite)")
    registros = []
    const = None
    if consts:
        consts = [consts[-1]]                                       # republicada: vale la última publicada (`traductor.elegir_constitucion`)
        reg = extraccion.extraer(consts[0], emp.razon_social, "constitucion", parseados_dir, a.rehacer)
        registros.append(reg)
        const = {"aviso": consts[0]["id"], "fecha": consts[0]["fecha"], "parsed": reg["resultado"]}
        print(f"   {consts[0]['id']}: constituida {reg['resultado'].get('incorporation_date')}, {len(reg['resultado'].get('partners') or [])} socios")
    else:
        print("   no hay constitución en la lista: el estado parte de cero.")
    resultados = {}
    for x in modifs:
        reg = extraccion.extraer(x, emp.razon_social, "modificacion", parseados_dir, a.rehacer)
        registros.append(reg)
        resultados[x["id"]] = reg["resultado"]
    # las rectificaciones se parsean DESPUÉS: la forma de `cambios` depende del aviso que corrigen
    parseados = {r["aviso"]: {"nro": nro_normalizado(r["resultado"].get("nro_aviso_interno")), "doc_type": r["doc_type"], "rubro": x["rubro"]}
                 for r in registros for x in con_texto if x["id"] == r["aviso"]}
    rectificaciones = []
    for x in rects:
        corregido = corregido_por(x, parseados)
        if corregido is None:                                       # la cita no resuelve: se parsea igual (el consolidador avisa que no la aplicó)
            corregido = x["rubro"] if x["rubro"].upper() in ("CONSTITUCION SA", "CONSTITUCION SAS", "CONTRATO SRL") else "modificacion"
            print(f"   OJO: {x['id']} no cita ningún aviso de la empresa; se parsea como corrección de: {corregido}")
        reg = extraccion.extraer(x, emp.razon_social, "rectificacion", parseados_dir, a.rehacer, rectifica=corregido)
        registros.append(reg)
        rectificaciones.append({"aviso": x["id"], "fecha": x["fecha"], "resultado": reg["resultado"]})
        print(f"   {x['id']}: rectifica {reg['resultado'].get('rectifica_nro_aviso_interno')} ({corregido}): {reg['resultado'].get('descripcion_cambio')}")
    viejos = extraccion.desactualizados(registros)
    if viejos:
        print(f"   OJO: {len(viejos)} aviso(s) guardados con otro modelo o prompt que los de hoy (no se reparsean solos; usar --rehacer): {viejos}")
    tin, tout = sum(r["tokens_in"] for r in registros), sum(r["tokens_out"] for r in registros)
    gasto = extraccion.costo(extraccion.version_actual("modificacion")["modelo"], tin, tout)

    (carpeta / "avisos.txt").write_text("\n\n".join(leer_aviso(x, resultados[x["id"]]) for x in modifs), encoding="utf-8")
    print("== 5. traductor + reductor")
    mods = [{"aviso": x["id"], "fecha": x["fecha"], "resultado": resultados[x["id"]]} for x in modifs]
    reg, est = consolidar(const, mods, rectificaciones)
    salida = [emp.razon_social, "", ficha(est), "", "LINEA DE TIEMPO", linea_de_tiempo(est)]
    if a.a_fecha:
        salida += ["", f"=== ESTADO AL {a.a_fecha} ===", ficha(reproducir(reg, hasta=a.a_fecha))]
    (carpeta / "vista.txt").write_text("\n".join(salida), encoding="utf-8")
    (carpeta / "registro.json").write_text(json.dumps({"personas": reg.personas, "ops": reg.ops, "advertencias": reg.advertencias}, ensure_ascii=False, indent=1), encoding="utf-8")
    print("\n".join(salida))
    print(f"\nTokens guardados en los parseos de esta empresa: {tin} in / {tout} out (US$ {gasto})  ·  archivos en {carpeta}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
