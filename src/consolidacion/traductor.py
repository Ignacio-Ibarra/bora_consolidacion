"""Traductor: de lo que parseó `bora_parser` a OPERACIONES para el reductor (`reductor.py`), resolviendo la identidad de las personas.

Es determinístico y no usa LLM ni red. Trabaja sobre dicts, sin importar `bora_parser`: el contrato es la forma de sus resultados.

- `Identidades`: decide si "Julio Fernando Sosa" y "Julio Fernando Sosa Buera" son la misma persona (DNI/CUIT, y si no, el nombre).
- `constitucion_a_ops`: la constitución ya parseada (el dump de `ParsedDataContratoSRL`, `ParsedDataConstSA` o `ParsedDataConstSAS`) -> constituir, suscribir, designar.
- `actos_a_ops`: el resultado de una modificación (el dump de `ParsedDataModificacion`, sin nulos) -> operaciones, aviso por aviso.
- `consolidar(constitucion, modificaciones)`: arma el `Registro` con todo y devuelve (registro, estado).
"""
import re
import unicodedata
from typing import Optional

from .reductor import Estado, Registro, _es_directorio, misma_direccion, reproducir
from .rectificaciones import aplicar_a_constitucion, nro_normalizado, reemplazar_ops


# ============================================================ identidad de personas
def _tokens(nombre: str) -> list[str]:
    s = unicodedata.normalize("NFKD", nombre or "").encode("ascii", "ignore").decode().lower()
    return [t for t in re.sub(r"[^a-z0-9 ]", " ", s).split() if t not in ("de", "del", "la", "los", "y")]


def _dni_de_cuit(cuit: Optional[int]) -> Optional[int]:
    """Un CUIT de persona humana es 2 dígitos + DNI (8) + verificador."""
    s = str(cuit or "")
    return int(s[2:-1]) if len(s) == 11 and s[:2] in ("20", "23", "24", "27") else None


def nombres_compatibles(a: str, b: str) -> bool:
    """Los tokens del nombre más corto están todos en el más largo (sin importar el orden); una inicial ('Jorge A') vale por cualquier
    palabra que empiece igual. El más corto debe tener al menos 2 palabras."""
    ta, tb = _tokens(a), _tokens(b)
    corto, largo = (ta, tb) if len(ta) <= len(tb) else (tb, ta)
    if len(corto) < 2:
        return False
    libres = list(largo)
    for t in sorted(corto, key=len, reverse=True):              # primero las palabras completas, después las iniciales
        for i, u in enumerate(libres):
            if u == t or (len(t) == 1 and u.startswith(t)):
                del libres[i]
                break
        else:
            return False
    return True


class Identidades:
    """Registro de personas: `resolver` devuelve el id (p1, p2...) de una persona nombrada en un aviso, creándola si no se conocía."""

    def __init__(self, personas: Optional[dict] = None):
        self.personas = personas if personas is not None else {}
        self.advertencias: list[str] = []
        self._memo: dict = {}                                     # (aviso, nombre, dni, cuit) -> id: la misma mención se resuelve una sola vez

    def _dnis(self, p: dict) -> set:
        return {x for x in (p.get("dni"), _dni_de_cuit(p.get("cuit"))) if x}

    def resolver(self, persona: dict, aviso: str = "") -> str:
        nombre, dni, cuit = persona["name"], persona.get("dni"), persona.get("cuit")
        clave = (aviso, nombre, dni, cuit)
        if clave not in self._memo:
            self._memo[clave] = self._resolver(persona, aviso)
        return self._memo[clave]

    def _resolver(self, persona: dict, aviso: str) -> str:
        nombre, dni, cuit = persona["name"], persona.get("dni"), persona.get("cuit")
        mios = self._dnis(persona)
        for pid, p in self.personas.items():                      # 1. mismo DNI o CUIT
            if (mios & self._dnis(p)) or (cuit and p.get("cuit") == cuit):
                return self._completar(pid, persona)
        candidatos = []                                          # 2. por nombre, salvo que los documentos digan que son distintos
        for pid, p in self.personas.items():
            if mios and self._dnis(p) and not (mios & self._dnis(p)):
                continue
            if p.get("ambigua"):                                 # una mención dudosa no sirve para identificar a otras
                continue
            if sorted(_tokens(nombre)) == sorted(_tokens(p["name"])):
                candidatos = [pid]                                # nombre idéntico: gana sobre los parecidos
                break
            if nombres_compatibles(nombre, p["name"]):
                candidatos.append(pid)
        if len(candidatos) == 1:
            return self._completar(candidatos[0], persona)
        if len(candidatos) > 1:
            self.advertencias.append(f"{aviso}: '{nombre}' podría ser {', '.join(self.personas[c]['name'] for c in candidatos)}; se la trata como una persona nueva")
        pid = f"p{len(self.personas) + 1}"
        self.personas[pid] = {"name": nombre, "dni": dni, "cuit": cuit}        # los domicilios van por operaciones, con su fecha
        if len(candidatos) > 1:
            self.personas[pid]["ambigua"] = True
        return pid

    def _completar(self, pid: str, persona: dict) -> str:
        p = self.personas[pid]
        if len(_tokens(persona["name"])) > len(_tokens(p["name"])):     # se queda con el nombre más completo
            p["name"] = persona["name"]
        for c in ("dni", "cuit"):
            if p.get(c) is None and persona.get(c) is not None:
                p[c] = persona[c]
        return pid


# ============================================================ traducción
_MESES = {m: f"{i:02d}" for i, m in enumerate(
    ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre"], 1)}


def _iso(fecha: Optional[str]) -> Optional[str]:
    """bora_parser devuelve fechas como DD/MM/YYYY; el reductor ordena por texto, así que van en ISO."""
    m = re.fullmatch(r"\s*(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})\s*", fecha or "")
    return f"{m.group(3)}-{int(m.group(2)):02d}-{int(m.group(1)):02d}" if m else fecha


def _cierre(c: Optional[str]) -> Optional[str]:
    """'30 de abril', '30.11', '31-12' -> 'DD/MM'."""
    c = (c or "").strip().lower()
    m = re.fullmatch(r"(\d{1,2})\s+de\s+([a-záéíóú]+)", c)
    if m and m.group(2) in _MESES:
        return f"{int(m.group(1)):02d}/{_MESES[m.group(2)]}"
    m = re.fullmatch(r"(\d{1,2})[/.-](\d{1,2})", c)
    return f"{int(m.group(1)):02d}/{int(m.group(2)):02d}" if m else (c or None)


def _cargo_norm(c: Optional[str], caracter: Optional[str] = None) -> Optional[str]:
    """'Socio Gerente', 'GERENCIA', 'gerente' -> 'gerente' (así el cese encuentra el cargo que se designó).
    El carácter se suma al cargo genérico: ('Director', 'suplente') -> 'director suplente'; ('Presidente', 'titular') sigue siendo 'presidente'."""
    if not c:
        return None
    t = [{"gerencia": "gerente", "presidencia": "presidente", "vicepresidencia": "vicepresidente", "directora": "director", "administradora": "administrador",
          "directores": "director"}.get(x, x) for x in _tokens(c) if x != "socio"]
    if caracter == "suplente" and "suplente" not in t:
        t.append("suplente")
    elif caracter == "titular" and t in (["director"], ["administrador"]):
        t.append("titular")
    return " ".join(t) or None


def _op(op: str, aviso: str, fecha: Optional[str], **campos) -> dict:
    d = {"op": op, "aviso": aviso, **{k: v for k, v in campos.items() if v is not None}}
    if fecha:
        d["fecha_acto"] = fecha
    return d


def _dom_real(persona: dict, pid: str, aviso: str, fecha: Optional[str]) -> list[dict]:
    d = persona.get("personal_address") or persona.get("legal_address")
    return [_op("domicilio_real", aviso, fecha, persona=pid, domicilio_real=d)] if d else []


def constitucion_a_ops(aviso: str, fecha_publicacion: str, parsed: dict, ident: Identidades) -> list[dict]:
    """`parsed`: dict con la forma de ParsedDataContratoSRL o ParsedDataConstSA."""
    f = _iso(parsed.get("incorporation_date"))
    cap = parsed.get("capital") or {}
    capital = {"monto": cap.get("total_amount") or parsed.get("capital_amount"), "cuotas": cap.get("total_cuotas") or cap.get("total_shares"),
               "valor_nominal": cap.get("cuota_nominal_value") or cap.get("share_nominal_value")}
    capital = {k: v for k, v in capital.items() if v is not None}
    ops = [_op("constituir", aviso, f, sede=parsed.get("company_address"), capital=capital or None, objeto=parsed.get("corporate_purpose"),
               plazo_anios=parsed.get("duration_years"), cierre=_cierre(parsed.get("fiscal_year_close")), tiene_sindicatura=parsed.get("has_sindicatura", parsed.get("has_fiscalizacion")))]
    for s in parsed.get("partners") or []:
        pid = ident.resolver(s, aviso)
        ops.append(_op("suscribir", aviso, f, persona=pid, cantidad=s.get("cuotas") if "cuotas" in s else s.get("shares")))
        ops += _dom_real(s, pid, aviso, f)
    for g in (parsed.get("gerentes") or []) + (parsed.get("directors") or []) + (parsed.get("administrators") or []):
        pid = ident.resolver(g, aviso)
        if misma_direccion(g.get("personal_address"), parsed.get("company_address")):
            # el parser pone el domicilio especial del gerente ("en la sede social") en personal_address: es especial, no real
            ops.append(_op("domicilio_especial", aviso, f, persona=pid, domicilio_especial=g["personal_address"]))
        else:
            ops += _dom_real(g, pid, aviso, f)
        if "gerentes" in parsed:                                  # SRL: role = titular/suplente
            ops.append(_op("designar", aviso, f, persona=pid, cargo="gerente", caracter=g.get("role") if g.get("role") in ("titular", "suplente") else None))
        else:                                                     # SA: directors (role = presidente, director...); SAS: administrators
            ops.append(_op("designar", aviso, f, persona=pid, cargo=_cargo_norm(g.get("role")) or ("administrador" if "administrators" in parsed else "director")))
    return ops


def _misma_cargo(a: Optional[str], b: Optional[str]) -> bool:
    return not a or not b or a == b


def _cesiones(c: dict, aviso: str, fecha: Optional[str], ident: Identidades) -> list[dict]:
    ceds = [(ident.resolver(x["persona"], aviso), x.get("cantidad")) for x in c.get("cedentes") or []]
    recs = [(ident.resolver(x["persona"], aviso), x.get("cantidad")) for x in c.get("cesionarios") or []]
    total = c.get("cantidad_total")
    ops = []

    if len(ceds) == 1 and len(recs) >= 1:
        (de, qc), uno = ceds[0], len(recs) == 1
        for a, qr in recs:
            q = qr if qr is not None else (qc if uno and qc is not None else (total if uno else None))
            ops.append(_op("ceder", aviso, fecha, de=de, a=a, cantidad=q))
    elif len(recs) == 1 and len(ceds) > 1:
        a = recs[0][0]
        for de, qc in ceds:
            ops.append(_op("ceder", aviso, fecha, de=de, a=a, cantidad=qc))
    elif ceds and recs:                                        # varias partes a cada lado: el texto no dice quién le cede a quién
        for de, _ in ceds:
            for a, _ in recs:
                ops.append(_op("ceder", aviso, fecha, de=de, a=a))
    return ops


def actos_a_ops(aviso: str, fecha_publicacion: str, modificacion: dict, ident: Identidades) -> list[dict]:
    """`modificacion`: dict con la forma de `actos.Modificacion`. Devuelve operaciones con ids de persona ya resueltos."""
    ops = []
    for a in modificacion.get("actos") or []:
        f = _iso(a.get("fecha"))

        def dom(persona, pid):
            if persona.get("special_address"):
                ops.append(_op("domicilio_especial", aviso, f, persona=pid, domicilio_especial=persona["special_address"]))
            ops.extend(_dom_real(persona, pid, aviso, f))

        desig = [(d, ident.resolver(d["persona"], aviso)) for d in a.get("designaciones") or []]
        for c in a.get("ceses") or []:
            pid = ident.resolver(c["persona"], aviso)
            if a.get("directorio_completo") and desig and _es_directorio(c.get("cargo") or "director"):
                dom(c["persona"], pid)                           # el directorio nuevo cierra todo el anterior: el cese explícito sobra (y su cargo a veces viene mal rotulado)
                continue
            if any(p == pid and _misma_cargo(_cargo_norm(c.get("cargo"), c.get("caracter")), _cargo_norm(d.get("cargo"), d.get("caracter"))) for d, p in desig):
                dom(c["persona"], pid)                           # renovación: cesa y se designa en el mismo acto, la designación gana
                continue
            ops.append(_op("cesar", aviso, f, persona=pid, cargo=_cargo_norm(c.get("cargo"), c.get("caracter")), caracter=c.get("caracter")))
            dom(c["persona"], pid)
        if a.get("directorio_completo") and desig:
            ops.append(_op("cerrar_directorio", aviso, f))             # después de los ceses explícitos y antes de las designaciones
        for d, pid in desig:
            ops.append(_op("designar", aviso, f, persona=pid, cargo=_cargo_norm(d.get("cargo"), d.get("caracter")), caracter=d.get("caracter")))
            dom(d["persona"], pid)
        for c in a.get("cesiones") or []:
            ops += _cesiones(c, aviso, f, ident)
            for x in (c.get("cedentes") or []) + (c.get("cesionarios") or []):
                dom(x["persona"], ident.resolver(x["persona"], aviso))
        if a.get("composicion_declarada"):                            # al final de los hechos del acto: es la foto de cómo quedó
            ops.append(_op("foto_titulares", aviso, f, titulares=[
                {"persona": ident.resolver(t["persona"], aviso), "cantidad": t.get("cantidad")} for t in a["composicion_declarada"]]))
            for t in a["composicion_declarada"]:
                dom(t["persona"], ident.resolver(t["persona"], aviso))
        if a.get("capital") and a["capital"].get("capital_nuevo") is not None:
            ops.append(_op("cambiar_capital", aviso, f, capital={"monto": a["capital"]["capital_nuevo"]}))
        if a.get("sede"):
            ops.append(_op("cambiar_sede", aviso, f, sede=a["sede"]["sede_nueva"]))
        if a.get("objeto"):
            ops.append(_op("cambiar_objeto", aviso, f, objeto=a["objeto"]["objeto_nuevo"], objeto_modo=a["objeto"].get("modo") or "reemplaza"))
        if a.get("plazo"):
            p = a["plazo"]
            if p.get("anios"):
                ops.append(_op("cambiar_plazo", aviso, f, plazo_anios=p["anios"]))
            else:
                ops.append(_op("nota", aviso, f, texto=f"plazo: {p.get('plazo_nuevo')}"))
        if a.get("cierre_ejercicio"):
            ops.append(_op("cambiar_cierre", aviso, f, cierre=_cierre(a["cierre_ejercicio"]["cierre"])))
        if a.get("sindicatura"):
            ops.append(_op("cambiar_sindicatura", aviso, f, tiene_sindicatura=a["sindicatura"]["tiene_sindicatura"]))
        if a.get("denominacion_cambio"):
            ops.append(_op("nota", aviso, f, texto=f"nueva denominación: {a['denominacion_cambio']['denominacion_nueva']}"))
        if a.get("transformacion"):
            ops.append(_op("nota", aviso, f, texto=f"transformación a {a['transformacion']['tipo_nuevo']}"))
        if a.get("jurisdiccion"):
            ops.append(_op("nota", aviso, f, texto=f"jurisdicción: {a['jurisdiccion']['destino_u_origen']}"))
        if a.get("subsanacion"):
            ops.append(_op("nota", aviso, f, texto="subsanación de la sociedad"))
    return ops


def elegir_constitucion(constituciones: list[dict]) -> tuple[Optional[dict], list[str]]:
    """De varias constituciones de la misma sociedad, la que vale: la ÚLTIMA publicada. Devuelve (elegida, advertencias).

    Una constitución republicada es el mismo edicto publicado de nuevo porque el anterior tenía un error; el instrumento se rehace con
    fecha nueva, así que la última es la corregida. Las anteriores se descartan y cada una deja una advertencia (que se pasa a `consolidar`).
    `constituciones`: [{"aviso", "fecha", "parsed"}]; el orden es por fecha de publicación y, a igual fecha, por id de aviso."""
    if not constituciones:
        return None, []
    ordenadas = sorted(constituciones, key=lambda c: (c["fecha"], c["aviso"]))
    elegida = ordenadas[-1]
    return elegida, [
        f"{c['aviso']}: constitución republicada; se usa {elegida['aviso']}, la última publicada, y esta se descarta" for c in ordenadas[:-1]
    ]


def consolidar(constitucion: Optional[dict], modificaciones: list[dict], rectificaciones: Optional[list[dict]] = None,
               advertencias: Optional[list[str]] = None) -> tuple[Registro, Estado]:
    """`constitucion`: {"aviso", "fecha", "parsed"} o None. `modificaciones`: [{"aviso", "fecha", "resultado"}] con `resultado` = dict de `ParsedDataModificacion`.
    `rectificaciones`: [{"aviso", "fecha", "resultado"}] con `resultado` = dict de `Rectificacion[...]` (`rectifica_nro_aviso_interno`, `descripcion_cambio`, `cambios`).

    Las personas se resuelven en orden cronológico de publicación, y los actos se aplican por fecha de acto. Las rectificaciones se aplican antes, al aviso
    que corrigen (se lo encuentra por su `nro_aviso_interno`); una cuyo aviso no está entre los dados no se aplica y deja una advertencia.
    `advertencias`: las que ya trae quien llama (por ejemplo las de `elegir_constitucion`); se suman a las de la consolidación."""
    ident = Identidades()
    avisos_extra: list[str] = list(advertencias or [])
    por_nro = {}                                                     # nro_aviso_interno -> ("constitucion", None) | ("modificacion", id de aviso)
    if constitucion and nro_normalizado(constitucion["parsed"].get("nro_aviso_interno")):
        por_nro[nro_normalizado(constitucion["parsed"]["nro_aviso_interno"])] = ("constitucion", constitucion["aviso"])
    for m in modificaciones:
        if nro_normalizado(m["resultado"].get("nro_aviso_interno")):
            por_nro[nro_normalizado(m["resultado"]["nro_aviso_interno"])] = ("modificacion", m["aviso"])
    rects = sorted(rectificaciones or [], key=lambda r: (r["fecha"], r["aviso"]))
    notas = []                                                       # (fecha, aviso, texto): lo que corrigió cada rectificación, para la línea de tiempo
    por_modificacion: dict[str, list[dict]] = {}
    parsed_const = constitucion["parsed"] if constitucion else None
    for r in rects:
        res = r["resultado"]
        citado = nro_normalizado(res.get("rectifica_nro_aviso_interno"))
        destino = por_nro.get(citado)
        if destino is None:
            avisos_extra.append(f"{r['aviso']}: rectifica el aviso {res.get('rectifica_nro_aviso_interno') or '(no cita ninguno)'}, que no está entre los avisos de la empresa; no se aplicó")
            continue
        notas.append((r["fecha"], r["aviso"], res.get("descripcion_cambio") or "rectificación"))
        if destino[0] == "constitucion":
            parsed_const, adv = aplicar_a_constitucion(parsed_const, res.get("cambios") or {}, nombres_compatibles)
            avisos_extra += [f"{r['aviso']}: {a}" for a in adv]
        else:
            por_modificacion.setdefault(destino[1], []).append(r)
    orden = []                                                       # (fecha de publicación, tipo, aviso): constitución, modificaciones y rectificaciones, en ese orden
    ops_de: dict[str, list[dict]] = {}
    if constitucion:
        orden.append((constitucion["fecha"], 0, constitucion["aviso"]))
        ops_de[constitucion["aviso"]] = constitucion_a_ops(constitucion["aviso"], constitucion["fecha"], parsed_const, ident)
    for m in sorted(modificaciones, key=lambda m: (m["fecha"], m["aviso"])):
        orden.append((m["fecha"], 1, m["aviso"]))
        ops_de[m["aviso"]] = actos_a_ops(m["aviso"], m["fecha"], m["resultado"], ident)
    for corregido, lista in por_modificacion.items():
        for r in lista:
            nuevas = actos_a_ops(r["aviso"], r["fecha"], r["resultado"].get("cambios") or {}, ident)
            ops_de[corregido], ops_de[r["aviso"]], adv = reemplazar_ops(ops_de[corregido], nuevas, r["aviso"])
            orden.append((r["fecha"], 2, r["aviso"]))
            avisos_extra += adv
    reg = Registro(personas=ident.personas, advertencias=ident.advertencias + avisos_extra)
    for fecha, _, aviso in orden:
        for o in ops_de[aviso]:
            o["fecha_efectiva"] = o.get("fecha_acto") or fecha
            reg.agregar(o)
    for fecha, aviso, texto in notas:
        reg.agregar({"op": "nota", "aviso": aviso, "texto": f"rectificación: {texto}", "fecha_efectiva": fecha})
    return reg, reproducir(reg)
