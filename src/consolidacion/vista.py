"""Vistas legibles del estado consolidado y chequeos generales (sin LLM)."""


def resumen(d: dict) -> str:
    P = {p["id"]: p for p in d["personas"]}

    def quien(i):
        p = P.get(i)
        return i if p is None else f"{p['name']} (DNI {p['dni'] or 's/d'})"

    L = [f"constituida {d['fecha_constitucion']}"]
    L.append(f"sede: {(d['sede'] or {}).get('direccion')}")
    L.append(f"objeto: {((d['objeto'] or {}).get('texto') or '')[:200]}...")
    c = d["capital"] or {}
    L.append(f"capital: {c.get('monto')}  cantidad {c.get('cantidad_cuotas_o_acciones')}  valor nominal {c.get('valor_nominal')}")
    L.append(f"plazo: {(d['plazo'] or {}).get('anios')} años   cierre: {d['cierre_ejercicio']}   sindicatura: {d['sindicatura']}")
    L.append("titulares: " + "; ".join(f"{quien(t['persona_id'])} [{t['cantidad']}]" for t in d["titulares"]))
    L.append("administradores: " + "; ".join(f"{quien(a['persona_id'])} [{a['cargo']}]" for a in d["administradores"]))
    L.append(f"personas registradas: {len(d['personas'])}  (no todas están vigentes)")
    L.append("avisos aplicados:")
    L += [f"  {a['aviso']}  {a['fecha_publicacion']}  {a['rubro']}: {'; '.join(a['actos'])}" for a in d["avisos_aplicados"]]
    L.append("advertencias:")
    L += [f"  - {x}" for x in d["advertencias"]] or ["  (ninguna)"]
    return "\n".join(L)


def chequeos_entre_pasos(anterior: dict, nuevo: dict) -> list[str]:
    """Problemas de persistencia entre dos estados consecutivos: lo que no debería perderse nunca."""
    problemas = []
    nuevos = {p["name"].lower(): p for p in nuevo["personas"]}
    for p in anterior["personas"]:
        q = nuevos.get(p["name"].lower())
        if q is None:
            problemas.append(f"persona borrada: {p['name']}")
            continue
        for campo in ("dni", "cuit", "nacionalidad", "estado_civil", "profesion", "fecha_nacimiento", "domicilio_real"):
            if p.get(campo) is not None and q.get(campo) != p[campo]:
                problemas.append(f"{p['name']}: {campo} {p[campo]!r} -> {q.get(campo)!r}")
    previos = [a["aviso"] for a in anterior["avisos_aplicados"]]
    if [a["aviso"] for a in nuevo["avisos_aplicados"]][:len(previos)] != previos:
        problemas.append("avisos_aplicados: se cambió o reordenó lo anterior")
    if anterior.get("objeto") and not nuevo.get("objeto"):
        problemas.append("objeto perdido")
    for campo in ("cierre_ejercicio", "plazo", "capital", "sindicatura", "fecha_constitucion"):
        if anterior.get(campo) and not nuevo.get(campo):
            problemas.append(f"{campo} perdido")
    return problemas
