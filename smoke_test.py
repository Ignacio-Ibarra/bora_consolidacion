"""Prueba de punta a punta con una empresa REAL (enfoque A). Gasta tokens y pega contra el BORA.

    uv run python smoke_test.py --nombre "FRIDENS S.R.L."            # busca por nombre
    uv run python smoke_test.py --cuit 30123456789 --id-aviso A77344 # por CUIT; id_aviso resuelve homónimos
    uv run python smoke_test.py --nombre "..." --modelo gemini-3.1-pro-preview --rehacer

Pasos: bora_historia (timeline) -> clasificar -> bora_extractor (textos, con caché) -> la constitución con bora_parser y las
modificaciones con `extraer_actos` (una llamada por aviso) -> traductor -> `ops.reproducir`. Todo queda en `data/<empresa>/smoke/`:
`constitucion.json`, `actos/<aviso>.json`, `registro.json` y `vista.txt` (estado, advertencias y línea de tiempo).
"""
import argparse
import json
import sys
from pathlib import Path

from bora_parser import ConstitucionResult, parse_document
from bora_parser.preprocessing.classifier import detect_document_type
from bora_parser.preprocessing.cleaner import clean_text

from consolidacion import config, extraer_actos, historia, textos
from consolidacion.ops import ficha, linea_de_tiempo, reproducir
from consolidacion.traductor import consolidar

RUBROS_CONSTITUCION = ("CONTRATO SRL", "CONSTITUCION")


def parsear_constitucion(aviso: dict, empresa: str, carpeta: Path, rehacer: bool) -> dict | None:
    f = carpeta / "constitucion.json"
    if f.exists() and not rehacer:
        return json.loads(f.read_text(encoding="utf-8"))
    anio, mes, dia = aviso["fecha"].split("-")
    meta = {"titulo_aviso": empresa, "cuerpo_aviso": aviso["texto"], "url_metadata": {"url": aviso["url"], "id_aviso": aviso["id"], "fecha_aviso": f"{dia}/{mes}/{anio}"},
            "json_metadata": {"rubro": aviso["rubro"], "fecha_desde": f"{dia}/{mes}/{anio}", "fecha_hasta": f"{dia}/{mes}/{anio}"}}
    salida = parse_document(meta, provider="gemini")
    res = getattr(salida, "result", salida)                       # parse_document devuelve un LLMParseOutput con .result
    if not isinstance(res, ConstitucionResult):
        print(f"  {aviso['id']} se detectó como rectificación/complemento, no como constitución: se ignora.")
        return None
    d = res.data.model_dump()
    f.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    return d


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
    ap.add_argument("--modelo", default=None)
    ap.add_argument("--a-fecha", dest="a_fecha", help="además, el estado a esa fecha (YYYY-MM-DD)")
    ap.add_argument("--rehacer-actos", dest="rehacer_actos", action="store_true", help="vuelve a llamar al LLM solo para las modificaciones")
    ap.add_argument("--rehacer", action="store_true", help="vuelve a llamar al LLM aunque haya caché")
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
    carpeta.mkdir(parents=True, exist_ok=True)

    print("== 2. textos (bora_extractor)")
    con_texto = [x for x in textos.bajar(entran, carpeta.parent) if x.get("texto")]
    sin = [x["id"] for x in entran if x["id"] not in {y["id"] for y in con_texto}]
    if sin:
        print("   sin texto:", sin)
    # El rubro no alcanza: un edicto que rectifica una constitución también sale como CONTRATO SRL. Se decide por el texto (como bora_parser).
    consts = [x for x in con_texto if x["rubro"].upper().startswith(RUBROS_CONSTITUCION) and detect_document_type(clean_text(x["texto"])) == "constitucion"]
    modifs = [x for x in con_texto if x not in consts]
    for x in modifs:
        if x["rubro"].upper().startswith(RUBROS_CONSTITUCION):
            print(f"   {x['id']} ({x['rubro']}) es una rectificación o complemento: se trata como modificación")
    print(f"   {len(consts)} constitución(es), {len(modifs)} modificación(es)")
    if len(consts) > 1:
        print("   OJO: hay más de una constitución (¿republicada?); se usa la primera.")

    print("== 3. constitución (bora_parser)")
    const = None
    if consts:
        parsed = parsear_constitucion(consts[0], emp.razon_social, carpeta, a.rehacer)
        if parsed:
            const = {"aviso": consts[0]["id"], "fecha": consts[0]["fecha"], "parsed": parsed}
            print(f"   {consts[0]['id']}: constituida {parsed.get('incorporation_date')}, {len(parsed.get('partners') or [])} socios")
    else:
        print("   no hay constitución en la lista: el estado parte de cero.")

    print("== 4. modificaciones (actos por aviso)")
    r = extraer_actos.correr(modifs, carpeta, etiqueta="actos", modelo=a.modelo, rehacer=a.rehacer or a.rehacer_actos) if modifs else {"resultados": {}, "costo_usd": 0}

    (carpeta / "avisos.txt").write_text("\n\n".join(
        [leer_aviso(x, r["resultados"][x["id"]]) for x in modifs if x["id"] in r["resultados"]]), encoding="utf-8")
    print("== 5. traductor + reductor")
    mods = [{"aviso": x["id"], "fecha": x["fecha"], "resultado": r["resultados"][x["id"]]} for x in modifs]
    reg, est = consolidar(const, mods)
    salida = [emp.razon_social, "", ficha(est), "", "LINEA DE TIEMPO", linea_de_tiempo(est)]
    if a.a_fecha:
        salida += ["", f"=== ESTADO AL {a.a_fecha} ===", ficha(reproducir(reg, hasta=a.a_fecha))]
    (carpeta / "vista.txt").write_text("\n".join(salida), encoding="utf-8")
    (carpeta / "registro.json").write_text(json.dumps({"personas": reg.personas, "ops": reg.ops, "advertencias": reg.advertencias}, ensure_ascii=False, indent=1), encoding="utf-8")
    print("\n".join(salida))
    print(f"\nCosto de las modificaciones: US$ {r.get('costo_usd')}  ·  archivos en {carpeta}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
