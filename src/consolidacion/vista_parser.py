"""Vistas y cambios entre pasos para el estado con la forma de bora_parser (modelo_parser.py).

Acá las personas NO tienen id: se emparejan entre pasos por DNI, después CUIT, después nombre (sin tildes ni mayúsculas, con
tolerancia a pequeñas variaciones). Un error de emparejamiento solo ensucia esta vista de cambios; el estado lo arma el LLM.
"""
import json
import unicodedata
from pathlib import Path


def _lista_socios(e: dict) -> list[dict]:
    return e.get("partners", [])


def _lista_cargos(e: dict) -> list[dict]:
    return e.get("gerentes", e.get("directors", []))


def _norm(nombre: str) -> frozenset:
    s = unicodedata.normalize("NFD", nombre or "").encode("ascii", "ignore").decode().lower()
    return frozenset(s.replace(".", " ").replace(",", " ").split())


def _mismo(a: dict, b: dict) -> bool:
    if a.get("dni") and b.get("dni"):
        return a["dni"] == b["dni"]
    if a.get("cuit") and b.get("cuit"):
        return a["cuit"] == b["cuit"]
    na, nb = _norm(a["name"]), _norm(b["name"])
    return bool(na and nb) and len(na & nb) / len(na | nb) >= 0.75


def _emparejar(ant: list[dict], new: list[dict]):
    """(pares, solo_ant, solo_new)."""
    pares, libres = [], list(ant)
    solo_new = []
    for n in new:
        m = next((a for a in libres if _mismo(a, n)), None)
        if m is None:
            solo_new.append(n)
        else:
            libres.remove(m)
            pares.append((m, n))
    return pares, libres, solo_new


def _cant(p: dict):
    return p.get("cuotas", p.get("shares"))


def cambios(anterior: dict | None, nuevo: dict) -> list[str]:
    ant = anterior or {}
    out = []
    pares, salen, entran = _emparejar(_lista_cargos(ant), _lista_cargos(nuevo))
    out += [f"entra al cargo [{p.get('role')}]: {p['name']}" for p in entran]
    out += [f"sale del cargo [{p.get('role')}]: {p['name']}" for p in salen]
    out += [f"{b['name']}: cargo {a.get('role')} -> {b.get('role')}" for a, b in pares if a.get("role") != b.get("role")]
    out += [f"{b['name']}: domicilio especial {a.get('special_address')} -> {b.get('special_address')}"
            for a, b in pares if a.get("special_address") != b.get("special_address")]
    pares, salen, entran = _emparejar(_lista_socios(ant), _lista_socios(nuevo))
    out += [f"entra como socio: {p['name']} [{_cant(p)}]" for p in entran]
    out += [f"sale como socio: {p['name']} (tenía {_cant(p)})" for p in salen]
    out += [f"socio {b['name']}: {_cant(a)} -> {_cant(b)}" for a, b in pares if _cant(a) != _cant(b)]
    for etiqueta, a, b in (
        ("sede", ant.get("company_address"), nuevo.get("company_address")),
        ("capital", (ant.get("capital") or {}).get("total_amount"), (nuevo.get("capital") or {}).get("total_amount")),
        ("plazo (años)", ant.get("duration_years"), nuevo.get("duration_years")),
        ("cierre de ejercicio", ant.get("fiscal_year_close"), nuevo.get("fiscal_year_close")),
        ("sindicatura", ant.get("has_sindicatura"), nuevo.get("has_sindicatura")),
        ("fecha de constitución", ant.get("incorporation_date"), nuevo.get("incorporation_date")),
    ):
        if a != b:
            out.append(f"{etiqueta}: {a} -> {b}")
    if ant.get("corporate_purpose") != nuevo.get("corporate_purpose"):
        out.append("objeto social modificado")
    return out


def cargar(carpeta_corrida: Path) -> tuple[list[dict], list[list[dict]]]:
    """(estados, avisos aplicados hasta cada paso) de una corrida con `tipo="SRL"/"SA"`."""
    c = Path(carpeta_corrida)
    orden = lambda p: int(p.name[4:p.name.index("_")])  # noqa: E731
    estados = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(c.glob("paso*_estado.json"), key=orden)]
    avisos = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(c.glob("paso*_avisos.json"), key=orden)]
    return estados, avisos


def linea_de_tiempo(estados: list[dict], avisos: list[list[dict]]) -> str:
    L, previo = [], None
    for k, e in enumerate(estados, 1):
        del_paso = [a for a in avisos[k - 1] if a["paso"] == k]
        L.append(f"== Paso {k}: " + ", ".join(f"{a['aviso']} ({a['fecha_publicacion']})" for a in del_paso))
        L += [f"   · {c}" for c in cambios(previo, e)] or ["   · (sin cambios en cargos, socios ni datos de la sociedad)"]
        previo = e
    return "\n".join(L)


def estado_al(estados: list[dict], avisos: list[list[dict]], fecha: str) -> dict | None:
    """Último estado cuyo último aviso se publicó el `fecha` o antes (fecha de PUBLICACIÓN, no del acto)."""
    elegido = None
    for e, av in zip(estados, avisos):
        if av and av[-1]["fecha_publicacion"] <= fecha:
            elegido = e
    return elegido


def resumen(d: dict) -> str:
    def persona(p):
        return f"{p['name']} (DNI {p.get('dni') or 's/d'})"
    f = d.get("fechas_acto") or {}
    c = d.get("capital") or {}
    L = [f"constituida {d.get('incorporation_date')}"]
    L.append(f"sede: {d.get('company_address')}  [acto {f.get('company_address')}]")
    L.append(f"objeto: {(d.get('corporate_purpose') or '')[:200]}...  [acto {f.get('corporate_purpose')}]")
    L.append(f"capital: {c.get('total_amount')}  cantidad {c.get('total_cuotas', c.get('total_shares'))}  valor nominal {c.get('cuota_nominal_value', c.get('share_nominal_value'))}  [acto {c.get('fecha_acto')}]")
    L.append(f"plazo: {d.get('duration_years')} años   cierre: {d.get('fiscal_year_close')}   sindicatura: {d.get('has_sindicatura')}")
    L.append("socios: " + "; ".join(f"{persona(p)} [{_cant(p)}] acto {p.get('fecha_acto')}" for p in _lista_socios(d)))
    L.append("cargos: " + "; ".join(f"{persona(p)} [{p.get('role')}] acto {p.get('fecha_acto')}, dom. especial: {p.get('special_address')}" for p in _lista_cargos(d)))
    L.append("advertencias:")
    L += [f"  - {x}" for x in d.get("advertencias", [])] or ["  (ninguna)"]
    return "\n".join(L)


def chequeos_entre_pasos(anterior: dict, nuevo: dict) -> list[str]:
    """Persistencia entre dos estados consecutivos: lo que no debería perderse nunca (datos de personas que siguen, datos de la sociedad)."""
    problemas = []
    for lista in (_lista_socios, _lista_cargos):
        pares, _, _ = _emparejar(lista(anterior), lista(nuevo))
        for a, b in pares:
            for campo in ("dni", "cuit", "nationality", "civil_status", "profession", "birth_date", "personal_address"):
                if a.get(campo) is not None and b.get(campo) is None:
                    problemas.append(f"{b['name']}: se perdió {campo} ({a[campo]!r})")
                elif a.get(campo) is not None and b.get(campo) != a[campo]:
                    problemas.append(f"{b['name']}: {campo} {a[campo]!r} -> {b[campo]!r}")
    for campo in ("incorporation_date", "corporate_purpose", "fiscal_year_close", "duration_years", "capital", "company_address"):
        if anterior.get(campo) and not nuevo.get(campo):
            problemas.append(f"{campo} perdido")
    return problemas
