"""Enfoque C: el LLM devuelve OPERACIONES y el programa mantiene el estado.

Piezas de este módulo (todo determinístico, sin LLM):
- `Respuesta` / `Operacion`: lo que devuelve el LLM (se manda como esquema). Las descripciones de los campos llegan al LLM.
- `Registro`: guarda las personas y las operaciones aceptadas. Resuelve los alias de personas nuevas y aplica las rectificaciones.
- `reproducir(registro)`: reconstruye el `Estado` desde cero aplicando las operaciones ordenadas por FECHA DE ACTO. Como siempre se
  reconstruye, un aviso publicado tarde con un acto viejo cae en su lugar y una rectificación se resuelve sin volver al LLM.
- `vista_compacta(estado)`: el texto corto del estado que ve el LLM en la siguiente llamada.
- `resumen`, `linea_de_tiempo`: vistas para leer el estado y su historia por fecha de acto.
"""
import re
import unicodedata
from dataclasses import asdict, dataclass, field
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field


# ============================================================ lo que devuelve el LLM
class _B(BaseModel):
    model_config = ConfigDict(extra="ignore")


class DatosPersona(_B):
    dni: Optional[int] = None
    cuit: Optional[int] = None
    nationality: Optional[str] = None
    civil_status: Optional[str] = None
    profession: Optional[str] = None
    birth_date: Optional[str] = Field(default=None, description="YYYY-MM-DD.")
    personal_address: Optional[str] = Field(default=None, description="Domicilio personal (real), completo. No es el domicilio especial ni la sede.")


class PersonaNueva(DatosPersona):
    """Una persona que el estado actual NO tiene en PERSONAS. Si ya figura ahí, no la declares: citala por su id."""
    alias: str = Field(description="Alias local para citarla en las operaciones de esta respuesta: n1, n2, n3...")
    name: str


class Capital(_B):
    monto: Optional[int] = Field(default=None, description="En pesos, sin puntos ni comas.")
    cuotas: Optional[int] = Field(default=None, description="Cantidad de cuotas o acciones.")
    valor_nominal: Optional[int] = None


TIPOS_OP = (
    "constituir", "suscribir", "ceder", "designar", "cesar", "ratificar", "cambiar_sede", "cambiar_capital", "cambiar_plazo",
    "cambiar_cierre", "cambiar_sindicatura", "cambiar_objeto", "completar_persona", "sin_efecto",
)


class Operacion(_B):
    """Un acto del aviso, expresado sobre el estado actual. Completá solo los campos que corresponden a `op`.

    - constituir: fecha_acto, capital, sede, objeto, plazo_anios, cierre, tiene_sindicatura (los que el aviso informe).
    - suscribir: persona y cantidad (cuotas o acciones que suscribe un socio fundador; cantidad null si no se informa).
    - ceder: de (cedente), a (cesionario), cantidad (null si el aviso no la dice).
    - designar: persona, cargo, caracter, domicilio_especial.
    - cesar: persona y cargo (renuncia, remoción o vencimiento).
    - ratificar: persona, cargo, domicilio_especial (se confirma a quien ya tenía el cargo).
    - cambiar_sede: sede. cambiar_capital: capital. cambiar_plazo: plazo_anios. cambiar_cierre: cierre. cambiar_sindicatura: tiene_sindicatura.
    - cambiar_objeto: objeto y objeto_modo ("reemplaza" o "agrega" si el aviso transcribe solo actividades nuevas).
    - completar_persona: persona y datos (datos personales que el aviso informa de alguien ya conocido).
    - sin_efecto: el aviso no contiene ningún acto societario (obligaciones negociables, convocatoria, balance...).
    """
    op: Literal[TIPOS_OP] = Field(description="Tipo de operación.")
    aviso: str = Field(description="Id del aviso del que sale esta operación, por ejemplo A133737.")
    fecha_acto: Optional[str] = Field(default=None, description="Fecha del acto (escritura, acta, reunión o instrumento) YYYY-MM-DD. No es la fecha de publicación ni la de certificación notarial. Null si el texto no la dice.")
    rectifica: Optional[str] = Field(default=None, description="Si este aviso RECTIFICA una operación de otro aviso, el id de ese aviso rectificado; esta operación reemplaza a la equivalente de aquel.")
    persona: Optional[str] = Field(default=None, description="Id de una persona conocida (p1, p2...) o alias de una nueva (n1...).")
    de: Optional[str] = Field(default=None, description="Cedente: id o alias.")
    a: Optional[str] = Field(default=None, description="Cesionario: id o alias.")
    cantidad: Optional[int] = Field(default=None, description="Cuotas o acciones. Null si el aviso no la informa; no la calcules ni la repartas por tu cuenta.")
    cargo: Optional[str] = Field(default=None, description="gerente, presidente, vicepresidente, director titular, director suplente, síndico, etc.")
    caracter: Optional[Literal["titular", "suplente"]] = None
    domicilio_especial: Optional[str] = Field(default=None, description="Domicilio especial constituido para notificaciones. No es la sede ni el domicilio personal.")
    sede: Optional[str] = Field(default=None, description="Sede social, completa.")
    capital: Optional[Capital] = None
    plazo_anios: Optional[int] = None
    cierre: Optional[str] = Field(default=None, description="Cierre del ejercicio, formato DD/MM, por ejemplo 31/10.")
    tiene_sindicatura: Optional[bool] = Field(default=None, description="True si se incorpora o hay sindicatura; False solo si el texto dice expresamente que se prescinde.")
    objeto: Optional[str] = Field(default=None, description="Texto del objeto social tal como lo transcribe el aviso.")
    objeto_modo: Optional[Literal["reemplaza", "agrega"]] = None
    datos: Optional[DatosPersona] = None


class Respuesta(_B):
    """Lo que devuelve el LLM por cada llamada."""
    personas_nuevas: list[PersonaNueva] = Field(default_factory=list)
    operaciones: list[Operacion] = Field(default_factory=list)


# ============================================================ registro
_CAMPOS_PERSONA = ("dni", "cuit", "nationality", "civil_status", "profession", "birth_date", "personal_address")
_PRIORIDAD = {"constituir": 0, "suscribir": 1}


def _clave(op: dict):
    """Qué identifica a una operación dentro de su aviso, para saber cuál reemplaza una rectificación."""
    t = op["op"]
    if t == "ceder":
        return (t, op.get("de"), op.get("a"))
    if t in ("designar", "cesar", "ratificar"):
        return (t, op.get("persona"), (op.get("cargo") or "").lower())
    if t in ("suscribir", "completar_persona"):
        return (t, op.get("persona"))
    return (t,)


@dataclass
class Registro:
    personas: dict = field(default_factory=dict)       # id -> datos de la persona, tal como se declararon
    ops: list = field(default_factory=list)            # operaciones aceptadas, con ids ya resueltos
    advertencias: list = field(default_factory=list)
    _seq: int = 0

    def _id_de(self, nueva: PersonaNueva) -> str:
        """Si el DNI o el CUIT ya pertenece a una persona conocida, es la misma; si no, crea una nueva."""
        for pid, p in self.personas.items():
            if (nueva.dni and p.get("dni") == nueva.dni) or (nueva.cuit and p.get("cuit") == nueva.cuit):
                for c in _CAMPOS_PERSONA:
                    if p.get(c) is None and getattr(nueva, c) is not None:
                        p[c] = getattr(nueva, c)
                return pid
        pid = f"p{len(self.personas) + 1}"
        self.personas[pid] = {"name": nueva.name, **{c: getattr(nueva, c) for c in _CAMPOS_PERSONA}}
        return pid

    def agregar(self, respuesta, fechas_publicacion: dict) -> None:
        """Incorpora la respuesta de una llamada. `fechas_publicacion`: aviso -> fecha de publicación (se usa si el acto no trae fecha)."""
        resp = respuesta if isinstance(respuesta, Respuesta) else Respuesta.model_validate(respuesta)
        alias = {n.alias: self._id_de(n) for n in resp.personas_nuevas}
        for o in resp.operaciones:
            d = o.model_dump(exclude_none=True)
            for campo in ("persona", "de", "a"):
                if campo in d:
                    d[campo] = alias.get(d[campo], d[campo])
            d["fecha_efectiva"] = d.get("fecha_acto") or fechas_publicacion.get(d["aviso"]) or ""
            if d.get("rectifica"):
                self._rectificar(d)
            else:
                d["orden"] = self._seq
                self._seq += 1
                self.ops.append(d)

    def _rectificar(self, nueva: dict) -> None:
        objetivo = nueva["rectifica"]
        for i, viejo in enumerate(self.ops):
            if viejo["aviso"] == objetivo and _clave(viejo) == _clave(nueva):
                if not nueva.get("fecha_acto"):                 # la rectificación no repite la fecha: conserva la original
                    nueva["fecha_efectiva"] = viejo["fecha_efectiva"]
                nueva["orden"] = viejo["orden"]
                nueva["reemplaza_a"] = viejo["aviso"]
                self.ops[i] = nueva
                return
        self.advertencias.append(f"{nueva['aviso']} rectifica {objetivo}, pero no hay una operación equivalente ({nueva['op']}) en ese aviso: se agrega como operación nueva")
        nueva["orden"] = self._seq
        self._seq += 1
        self.ops.append(nueva)


# ============================================================ estado y aplicador
@dataclass
class Estado:
    personas: dict
    fecha_constitucion: Optional[str] = None
    socios: dict = field(default_factory=dict)      # id -> {cantidad, fecha_acto, aviso}
    cargos: list = field(default_factory=list)      # {persona, cargo, caracter, domicilio_especial, fecha_acto, aviso}
    datos: dict = field(default_factory=dict)       # sede, capital, plazo_anios, cierre, sindicatura, objeto -> {valor, fecha_acto, aviso}
    eventos: list = field(default_factory=list)     # (fecha_acto, aviso, texto): la historia por fecha de acto
    advertencias: list = field(default_factory=list)

    def a_dict(self) -> dict:
        return asdict(self)


_ABREV = {"av": "avenida", "avda": "avenida", "cap": "capital", "fed": "federal"}


def _tokens_dir(d: str) -> set:
    s = unicodedata.normalize("NFKD", d or "").encode("ascii", "ignore").decode().lower()
    s = re.sub(r"\bc\.?\s*a\.?\s*b\.?\s*a\b\.?", "caba", s)         # C.A.B.A. -> caba
    s = s.replace(".", " ")                                        # Av.de -> av de, Bs.As. -> bs as
    s = re.sub(r"(\d)\s*[oº°]\b", r"\1", s)                    # 8o, 8º, 8° -> 8
    return {_ABREV.get(t, t) for t in re.sub(r"[^a-z0-9 ]", " ", s).split() if t not in ("de", "del", "la", "los", "y", "ciudad", "autonoma", "buenos", "aires")}


def misma_direccion(a: Optional[str], b: Optional[str]) -> bool:
    """Misma dirección escrita distinto ('Víctor Martínez 498, CABA' / 'Victor Martinez 498 CABA'; 'Av.' / 'Avda.')."""
    A, B = _tokens_dir(a), _tokens_dir(b)
    return bool(A and B) and len(A & B) / min(len(A), len(B)) >= 0.85


def _ev(est: Estado, op: dict, texto: str) -> None:
    est.eventos.append((op["fecha_efectiva"], op["aviso"], texto))


def _nom(est: Estado, pid) -> str:
    return est.personas.get(pid, {}).get("name", str(pid))


def _existe(est: Estado, op: dict, *campos) -> bool:
    ok = True
    for c in campos:
        pid = op.get(c)
        if pid is not None and pid not in est.personas:
            est.advertencias.append(f"{op['aviso']}: la operación {op['op']} cita una persona desconocida ({pid}); no se aplicó")
            ok = False
    return ok


def _poner(est: Estado, campo: str, valor, op: dict, texto: str) -> None:
    est.datos[campo] = {"valor": valor, "fecha_acto": op["fecha_efectiva"], "aviso": op["aviso"]}
    _ev(est, op, texto)


def _aplicar(est: Estado, op: dict) -> None:
    t, f, av = op["op"], op["fecha_efectiva"], op["aviso"]
    if t == "constituir":
        est.fecha_constitucion = op.get("fecha_acto") or f
        for campo, clave in (("sede", "sede"), ("plazo_anios", "plazo_anios"), ("cierre", "cierre"), ("sindicatura", "tiene_sindicatura")):
            if clave in op:
                _poner(est, campo, op[clave], op, "")
        if "capital" in op:
            _poner(est, "capital", op["capital"], op, "")
        if "objeto" in op:
            _poner(est, "objeto", op["objeto"], op, "")
        est.eventos.append((f, av, "constitución de la sociedad"))
    elif t == "suscribir":
        if _existe(est, op, "persona"):
            est.socios[op["persona"]] = {"cantidad": op.get("cantidad"), "fecha_acto": f, "aviso": av}
            _ev(est, op, f"{_nom(est, op['persona'])} suscribe {op.get('cantidad')}")
    elif t == "ceder":
        _ceder(est, op)
    elif t == "designar":
        if _existe(est, op, "persona"):
            _cargo(est, op, crear_aviso=False)
            _ev(est, op, f"designado {op.get('cargo')}: {_nom(est, op['persona'])}")
    elif t == "ratificar":
        if _existe(est, op, "persona"):
            _cargo(est, op, crear_aviso=True)
            _ev(est, op, f"ratificado {op.get('cargo')}: {_nom(est, op['persona'])}")
    elif t == "cesar":
        if _existe(est, op, "persona"):
            pid, cargo = op["persona"], (op.get("cargo") or "").lower()
            quedan = [c for c in est.cargos if not (c["persona"] == pid and (not cargo or c["cargo"].lower() == cargo))]
            if len(quedan) == len(est.cargos):
                est.advertencias.append(f"{av}: cesa a {_nom(est, pid)} como {op.get('cargo')}, pero no tenía ese cargo en el estado")
            est.cargos = quedan
            _ev(est, op, f"cesa {op.get('cargo') or 'en todos sus cargos'}: {_nom(est, pid)}")
    elif t == "cambiar_sede" and "sede" in op:
        _poner(est, "sede", op["sede"], op, f"sede: {op['sede']}")
    elif t == "cambiar_capital" and "capital" in op:
        _poner(est, "capital", op["capital"], op, f"capital: {op['capital'].get('monto')}")
    elif t == "cambiar_plazo" and "plazo_anios" in op:
        _poner(est, "plazo_anios", op["plazo_anios"], op, f"plazo: {op['plazo_anios']} años")
    elif t == "cambiar_cierre" and "cierre" in op:
        _poner(est, "cierre", op["cierre"], op, f"cierre de ejercicio: {op['cierre']}")
    elif t == "cambiar_sindicatura" and "tiene_sindicatura" in op:
        _poner(est, "sindicatura", op["tiene_sindicatura"], op, f"sindicatura: {op['tiene_sindicatura']}")
    elif t == "cambiar_objeto" and "objeto" in op:
        previo = est.datos.get("objeto", {}).get("valor")
        nuevo = f"{previo} {op['objeto']}" if op.get("objeto_modo") == "agrega" and previo else op["objeto"]
        _poner(est, "objeto", nuevo, op, "objeto social " + ("ampliado" if op.get("objeto_modo") == "agrega" else "reemplazado"))
    elif t in ("domicilio_especial", "domicilio_real"):   # los emite el traductor del enfoque A; no forman parte del esquema del LLM (enfoque C)
        valor = op.get(t)
        if _existe(est, op, "persona") and valor:
            p = est.personas[op["persona"]]
            hist = p.setdefault("domicilios_especiales" if t == "domicilio_especial" else "domicilios_reales", [])
            if not hist or not misma_direccion(hist[-1]["valor"], valor):    # solo si cambia: un aviso repetido o escrito distinto no suma
                hist.append({"valor": valor, "fecha_acto": f, "aviso": av})
                _ev(est, op, f"{'domicilio especial' if t == 'domicilio_especial' else 'domicilio real'} de {_nom(est, op['persona'])}: {valor}")
            p["special_address" if t == "domicilio_especial" else "personal_address"] = valor
    elif t == "cerrar_directorio":                      # el acto designa el directorio completo: los cargos del directorio que no se renuevan terminan
        quedan = [c for c in est.cargos if not _es_directorio(c["cargo"])]
        cerrados = [c for c in est.cargos if _es_directorio(c["cargo"])]
        est.cargos = quedan
        if cerrados:
            _ev(est, op, "nuevo directorio: terminan " + ", ".join(f"{c['cargo']} {_nom(est, c['persona'])}" for c in cerrados))
    elif t == "foto_titulares":                         # composición que declara el aviso: manda sobre lo calculado con las cesiones
        nuevos = {x["persona"]: x.get("cantidad") for x in op.get("titulares") or [] if x["persona"] in est.personas}
        # las dudas de las cesiones de este mismo aviso (tenencia previa desconocida, cedente que no figuraba) quedan resueltas por la foto
        est.advertencias = [w for w in est.advertencias if not (w.startswith(f"{av}:") and any(
            x in w for x in ("no figuraba como socio", "tenencia previa era desconocida", "sin cantidad")))]
        for pid in est.socios:
            if pid not in nuevos:
                est.advertencias.append(f"{av}: {_nom(est, pid)} figuraba como titular y la composición declarada ya no lo incluye; se lo quitó")
            elif nuevos[pid] is not None and est.socios[pid].get("cantidad") not in (None, nuevos[pid]):
                est.advertencias.append(f"{av}: {_nom(est, pid)} tenía {est.socios[pid]['cantidad']} según lo calculado y el aviso declara {nuevos[pid]}; se usa lo declarado")
        est.socios = {pid: {"cantidad": q, "fecha_acto": f, "aviso": av, "declarada": True} for pid, q in nuevos.items()}
        _ev(est, op, "composición declarada: " + ", ".join(f"{_nom(est, p)} ({q if q is not None else 's/cantidad'})" for p, q in nuevos.items()))
    elif t == "nota":                                   # cambios que no modifican el estado (denominación, transformación...): solo historia
        _ev(est, op, op.get("texto", ""))
    elif t == "completar_persona":
        if _existe(est, op, "persona"):
            p = est.personas[op["persona"]]
            for c, v in (op.get("datos") or {}).items():
                if p.get(c) is None:
                    p[c] = v
                elif p[c] != v:
                    est.advertencias.append(f"{av}: {_nom(est, op['persona'])} ya tenía {c}={p[c]!r} y el aviso informa {v!r}; se conserva el primero")
    # sin_efecto y los tipos incompletos no cambian nada


def _es_directorio(cargo: str) -> bool:
    c = (cargo or "").lower()
    return "presidente" in c or "director" in c or "administrador" in c


def _cargo(est: Estado, op: dict, crear_aviso: bool) -> None:
    pid, cargo = op["persona"], op.get("cargo") or ""
    existente = next((c for c in est.cargos if c["persona"] == pid and c["cargo"].lower() == cargo.lower()), None)
    if existente is None:
        if crear_aviso:
            est.advertencias.append(f"{op['aviso']}: ratifica a {_nom(est, pid)} como {cargo}, que no figuraba con ese cargo; se lo agregó")
        est.cargos.append({"persona": pid, "cargo": cargo, "caracter": op.get("caracter"),
                           "domicilio_especial": op.get("domicilio_especial"), "fecha_acto": op["fecha_efectiva"], "aviso": op["aviso"]})
    else:
        existente["fecha_acto"], existente["aviso"] = op["fecha_efectiva"], op["aviso"]
        if op.get("domicilio_especial"):
            existente["domicilio_especial"] = op["domicilio_especial"]
        if op.get("caracter"):
            existente["caracter"] = op["caracter"]


def _ceder(est: Estado, op: dict) -> None:
    if not _existe(est, op, "de", "a"):
        return
    de, a, q = op["de"], op["a"], op.get("cantidad")
    f, av = op["fecha_efectiva"], op["aviso"]
    texto = f"{_nom(est, de)} cede {q if q is not None else '(sin cantidad)'} a {_nom(est, a)}"
    if q is None:
        est.advertencias.append(f"{av}: cesión de {_nom(est, de)} a {_nom(est, a)} sin cantidad; las tenencias de ambos quedan sin determinar")
        for pid in (de, a):
            est.socios.setdefault(pid, {})
            est.socios[pid].update(cantidad=None, fecha_acto=f, aviso=av)
        _ev(est, op, texto)
        return
    cedente = est.socios.get(de)
    if cedente is None:
        est.advertencias.append(f"{av}: {_nom(est, de)} cede {q} pero no figuraba como socio en el estado; su tenencia previa era desconocida")
    elif cedente["cantidad"] is None:
        est.advertencias.append(f"{av}: {_nom(est, de)} cede {q} y su tenencia previa era desconocida; queda sin determinar")
    else:
        cedente["cantidad"] -= q
        cedente["fecha_acto"], cedente["aviso"] = f, av
        if cedente["cantidad"] < 0:
            est.advertencias.append(f"{av}: {_nom(est, de)} cede {q} y solo tenía {cedente['cantidad'] + q}")
        if cedente["cantidad"] == 0:
            del est.socios[de]
    if cedente is not None and cedente["cantidad"] is None:
        cedente["fecha_acto"], cedente["aviso"] = f, av
    receptor = est.socios.get(a)
    if receptor is None:
        est.socios[a] = {"cantidad": q, "fecha_acto": f, "aviso": av}
    elif receptor["cantidad"] is not None:
        receptor.update(cantidad=receptor["cantidad"] + q, fecha_acto=f, aviso=av)
    else:
        receptor.update(fecha_acto=f, aviso=av)       # tenencia previa desconocida: sigue desconocida
    _ev(est, op, texto)


def _validar(est: Estado) -> None:
    cap = (est.datos.get("capital") or {}).get("valor") or {}
    conocidas = [s["cantidad"] for s in est.socios.values()]
    if cap.get("cuotas") and conocidas and all(c is not None for c in conocidas):
        suma = sum(conocidas)
        if suma != cap["cuotas"]:
            est.advertencias.append(f"las tenencias suman {suma} y el capital tiene {cap['cuotas']} cuotas o acciones")


def reproducir(registro: Registro, hasta: Optional[str] = None) -> Estado:
    """Reconstruye el estado desde cero, aplicando las operaciones por fecha de acto (y, a igual fecha, en el orden en que llegaron).

    `hasta` (YYYY-MM-DD): el estado a esa fecha, con los actos hasta ese día inclusive."""
    est = Estado(personas={k: dict(v) for k, v in registro.personas.items()}, advertencias=list(registro.advertencias))
    ops = [o for o in registro.ops if not hasta or o["fecha_efectiva"] <= hasta]
    for op in sorted(ops, key=lambda o: (o["fecha_efectiva"], _PRIORIDAD.get(o["op"], 2), o["orden"])):
        _aplicar(est, op)
    _validar(est)
    est.eventos.sort(key=lambda e: e[0])
    return est


# ============================================================ vistas
def vista_compacta(est: Estado) -> str:
    """El texto que ve el LLM: lo necesario para citar personas por id y distinguir un cambio real de una repetición."""
    def v(campo):
        return (est.datos.get(campo) or {}).get("valor")

    def persona(pid, p):
        return f"{pid} {p['name']} " + (f"DNI {p['dni']}" if p.get("dni") else "(sin DNI)")

    L = ["PERSONAS: " + "; ".join(persona(i, p) for i, p in est.personas.items()) if est.personas else "PERSONAS: (ninguna)"]
    L.append("CARGOS: " + ("; ".join(f"{c['persona']} {c['cargo']}" + (f" {c['caracter']}" if c.get("caracter") else "") for c in est.cargos) or "(ninguno)"))
    L.append("SOCIOS: " + ("; ".join(f"{i} [{s['cantidad'] if s['cantidad'] is not None else '?'}]" for i, s in est.socios.items()) or "(ninguno)"))
    cap = v("capital") or {}
    cap_txt = "desconocido" if not cap else f"{cap.get('monto')}" + (f" ({cap['cuotas']} cuotas de {cap['valor_nominal']})" if cap.get("cuotas") and cap.get("valor_nominal") else "")
    L.append(f"SEDE: {v('sede') or 'desconocida'} · CAPITAL: {cap_txt}")
    sind = {True: "sí", False: "no", None: "desconocida"}[v("sindicatura")]
    L.append(f"PLAZO: {str(v('plazo_anios')) + ' años' if v('plazo_anios') else 'desconocido'} · CIERRE: {v('cierre') or 'desconocido'} · SINDICATURA: {sind}")
    obj = est.datos.get("objeto")
    if obj:
        txt = obj["valor"] if len(obj["valor"]) <= 80 else obj["valor"][:80] + "…"
        L.append(f'OBJETO: [ref {obj["aviso"]}] "{txt}"')
    else:
        L.append("OBJETO: desconocido")
    return "\n".join(L)


def resumen(est: Estado) -> str:
    """Estado completo, legible: con todos los datos de las personas y las fechas de acto."""
    def v(campo):
        return (est.datos.get(campo) or {}).get("valor")

    def pers(pid):
        p = est.personas.get(pid, {})
        return f"{p.get('name', pid)} (DNI {p.get('dni') or 's/d'})"
    L = [f"constituida {est.fecha_constitucion}", f"sede: {v('sede')}  [acto {(est.datos.get('sede') or {}).get('fecha_acto')}]"]
    obj = v("objeto") or ""
    L.append(f"objeto: {obj[:200]}{'...' if len(obj) > 200 else ''}  [acto {(est.datos.get('objeto') or {}).get('fecha_acto')}]")
    L.append(f"capital: {v('capital')}  plazo: {v('plazo_anios')}  cierre: {v('cierre')}  sindicatura: {v('sindicatura')}")
    L.append("socios: " + "; ".join(f"{pers(i)} [{s['cantidad']}] acto {s['fecha_acto']}" for i, s in est.socios.items()))
    L.append("cargos: " + "; ".join(f"{pers(c['persona'])} [{c['cargo']}] acto {c['fecha_acto']}, dom. especial: {c['domicilio_especial'] or est.personas.get(c['persona'], {}).get('special_address')}" for c in est.cargos))
    L.append("advertencias:")
    L += [f"  - {x}" for x in est.advertencias] or ["  (ninguna)"]
    return "\n".join(L)


def linea_de_tiempo(est: Estado) -> str:
    """La historia por fecha de acto (no de publicación)."""
    return "\n".join(f"{f}  {texto}  ({aviso})" for f, aviso, texto in est.eventos if texto)


def ficha(est: Estado) -> str:
    """Lo que se quiere saber de la empresa: constitución, sede, objeto, titulares y directivos con documento y domicilios."""
    def v(campo):
        return (est.datos.get(campo) or {}).get("valor")

    def quien(pid):
        p = est.personas.get(pid, {})
        doc = " · ".join(x for x in (f"DNI {p['dni']}" if p.get("dni") else "", f"CUIT {p['cuit']}" if p.get("cuit") else "") if x) or "sin documento"
        reales = [d["valor"] for d in p.get("domicilios_reales", [])]
        esp = [d["valor"] for d in p.get("domicilios_especiales", [])]
        dom = "; ".join(x for x in (("real: " + " | ".join(reales)) if reales else "", ("especial: " + " | ".join(esp)) if esp else "") if x) or "sin domicilio"
        return f"{p.get('name', pid)} ({doc}) — {dom}"

    objeto = v("objeto") or ""
    L = [f"Constituida: {est.fecha_constitucion}", f"Sede: {v('sede')}",
         f"Objeto ({len(objeto)} caracteres): {objeto[:400]}{'…' if len(objeto) > 400 else ''}", "", "TITULARES:"]
    L += [f"  - {quien(i)} — tenencia: {s['cantidad'] if s.get('cantidad') is not None else 'desconocida'}" for i, s in est.socios.items()] or ["  (ninguno conocido)"]
    L += ["", "DIRECTIVOS:"]
    L += [f"  - {c['cargo']}: {quien(c['persona'])}" for c in est.cargos] or ["  (ninguno conocido)"]
    if est.advertencias:
        L += ["", "ADVERTENCIAS:"] + [f"  - {x}" for x in est.advertencias]
    return "\n".join(L)
