"""Historia de estados: cómo estaba conformada la empresa después de cada paso, y qué cambió entre pasos.

Todo es determinístico y se calcula sobre los estados que ya guardó `consolidar.correr` (`pasoK_estado.json`).
No hace falta emparejar nombres entre avisos: las personas ya vienen con un `id` estable que asignó el LLM, y los cambios
se detectan comparando por ese id. Para tener un estado por CADA aviso hay que correr con `por_lote=1`; con lotes mayores
hay un estado por lote.
"""
import json
from pathlib import Path


def cargar(carpeta_corrida: Path) -> list[dict]:
    """Lee los estados de una corrida (`data/<empresa>/<etiqueta>/`) en orden de paso."""
    archivos = sorted(Path(carpeta_corrida).glob("paso*_estado.json"), key=lambda p: int(p.name[4:p.name.index("_")]))
    return [json.loads(p.read_text(encoding="utf-8")) for p in archivos]


def _nombres(*estados: dict) -> dict:
    n = {}
    for e in estados:
        for p in (e or {}).get("personas", []):
            n[p["id"]] = p["name"]
    return n


def cambios(anterior: dict | None, nuevo: dict) -> list[str]:
    """Qué cambió entre dos estados consecutivos (`anterior` puede ser None para el primero)."""
    ant = anterior or {}
    nm = _nombres(ant, nuevo)
    nom = lambda i: nm.get(i, i)  # noqa: E731
    out = []

    # Administradores: por (persona, cargo)
    a_ant = {(a["persona_id"], a["cargo"]) for a in ant.get("administradores", [])}
    a_new = {(a["persona_id"], a["cargo"]) for a in nuevo.get("administradores", [])}
    out += [f"entra como {c}: {nom(i)}" for i, c in sorted(a_new - a_ant, key=lambda x: nom(x[0]))]
    out += [f"sale de {c}: {nom(i)}" for i, c in sorted(a_ant - a_new, key=lambda x: nom(x[0]))]

    # Titulares: por persona, con cantidad
    t_ant = {t["persona_id"]: t.get("cantidad") for t in ant.get("titulares", [])}
    t_new = {t["persona_id"]: t.get("cantidad") for t in nuevo.get("titulares", [])}
    for i in sorted(t_new.keys() - t_ant.keys(), key=nom):
        out.append(f"entra como titular: {nom(i)} [{t_new[i]}]")
    for i in sorted(t_ant.keys() - t_new.keys(), key=nom):
        out.append(f"sale como titular: {nom(i)} (tenía {t_ant[i]})")
    for i in sorted(t_new.keys() & t_ant.keys(), key=nom):
        if t_new[i] != t_ant[i]:
            out.append(f"titular {nom(i)}: {t_ant[i]} -> {t_new[i]}")

    # Datos de la sociedad
    def val(e, *ruta):
        for r in ruta:
            e = (e or {}).get(r) if isinstance(e, dict) else None
        return e
    for etiqueta, ruta in (("sede", ("sede", "direccion")), ("capital", ("capital", "monto")), ("plazo (años)", ("plazo", "anios")),
                           ("cierre de ejercicio", ("cierre_ejercicio",)), ("denominación", ("denominacion",)),
                           ("fecha de constitución", ("fecha_constitucion",))):
        a, b = val(ant, *ruta), val(nuevo, *ruta)
        if a != b:
            out.append(f"{etiqueta}: {a} -> {b}")
    if val(ant, "objeto", "texto") != val(nuevo, "objeto", "texto"):
        out.append("objeto social modificado")
    if val(ant, "sindicatura") != val(nuevo, "sindicatura"):
        out.append(f"sindicatura: {val(ant, 'sindicatura')} -> {val(nuevo, 'sindicatura')}")
    return out


def linea_de_tiempo(estados: list[dict]) -> str:
    """Un bloque por paso: los avisos aplicados y los cambios que produjeron."""
    L, previo, vistos = [], None, 0
    for k, e in enumerate(estados, 1):
        aplicados = e.get("avisos_aplicados", [])[vistos:]
        vistos = len(e.get("avisos_aplicados", []))
        L.append(f"== Paso {k}: " + ", ".join(f"{a['aviso']} ({a['fecha_publicacion']})" for a in aplicados))
        L += [f"   · {c}" for c in cambios(previo, e)] or ["   · (sin cambios en administradores, titulares ni datos de la sociedad)"]
        previo = e
    return "\n".join(L)


def estado_al(estados: list[dict], fecha: str) -> dict | None:
    """Último estado cuyo último aviso aplicado se publicó el `fecha` (YYYY-MM-DD) o antes.

    OJO: es la fecha de PUBLICACIÓN, no la del acto. Un aviso se publica meses después de lo que resolvió, así que esto
    es "lo que el BORA permitía saber a esa fecha", no necesariamente "cómo estaba la empresa ese día".
    """
    elegido = None
    for e in estados:
        aplicados = e.get("avisos_aplicados", [])
        if aplicados and aplicados[-1]["fecha_publicacion"] <= fecha:
            elegido = e
    return elegido
