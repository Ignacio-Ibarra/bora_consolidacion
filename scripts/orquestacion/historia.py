"""Paso 1: buscar la sociedad en bora_historia y decidir de qué tipo es cada aviso (router de bora_historia)."""
from dataclasses import dataclass, field
from typing import Callable, Optional

from bora_historia import Estado, TimelineClient, TipoAviso, TipoDerivado, derivar_tipo
from bora_historia.tipos import ASUNTOS_CONSTITUCION
from bora_parser.preprocessing.classifier import detect_document_type
from bora_parser.preprocessing.cleaner import clean_text

from . import config


@dataclass
class Empresa:
    razon_social: str
    tipo: str
    avisos: list[dict]                      # id, fecha (YYYY-MM-DD), rubro, asuntos, url
    estado_busqueda: str = ""
    candidatas: list[str] = field(default_factory=list)


def url_aviso(id_aviso: str, fecha: str) -> str:
    return f"https://www.boletinoficial.gob.ar/detalleAviso/segunda/{id_aviso}/{fecha.replace('-', '')}"


def buscar_empresa(*, cuit: Optional[str] = None, nombre: Optional[str] = None, id_aviso: Optional[str] = None) -> Empresa:
    """Busca por CUIT o por nombre. `id_aviso` resuelve homónimos. Falla si no hay exactamente una sociedad."""
    cliente = TimelineClient(min_intervalo=0.5)
    if cuit:
        b = cliente.buscar_por_cuit(cuit, id_aviso=id_aviso)
    elif nombre:
        b = cliente.buscar_sociedad(nombre, id_aviso=id_aviso)
    else:
        raise ValueError("Pasá cuit= o nombre=.")
    if b.estado != Estado.ENCONTRADA:
        nombres = [f"{s.razon_social} ({s.total_avisos} avisos)" for s in b.sociedades] or b.candidatas
        raise LookupError(f"Búsqueda {b.estado.value}: {nombres}. Probá con otro nombre, o con id_aviso= para resolver homónimos.")
    s = b.sociedad
    avisos = sorted(
        ({"id": a.id_aviso, "fecha": a.fecha_publicado.isoformat(), "rubro": a.rubro, "asuntos": list(a.asuntos),
          "url": url_aviso(a.id_aviso, a.fecha_publicado.isoformat())} for a in s.avisos),
        key=lambda a: (a["fecha"], a["id"]),
    )
    return Empresa(razon_social=s.razon_social, tipo=s.tipo, avisos=avisos, estado_busqueda=b.estado.value)


def clasificar(avisos: list[dict]) -> tuple[list[dict], list[dict]]:
    """Separa (entran, registro). Registro: rubro fuera de la lista, asunto excluido o aviso histórico (H, sin texto)."""
    entran, registro = [], []
    for a in avisos:
        motivo = None
        if a["id"].startswith("H"):
            motivo = "aviso histórico (PDF, sin texto)"
        elif not a["rubro"].upper().startswith(config.RUBROS_ENTRADA):
            motivo = "rubro fuera de constitución/modificación"
        elif any(x.upper() in config.ASUNTOS_EXCLUIDOS for x in a["asuntos"]):
            motivo = "asunto excluido"
        (registro if motivo else entran).append({**a, "motivo": motivo} if motivo else a)
    return entran, registro


def tipo_de_aviso(aviso: dict, avisos: list[dict], texto: str, tiene_domicilio: Optional[Callable[[], bool]] = None) -> TipoDerivado:
    """Tipo del aviso según el router de bora_historia. El regex (bora_parser) sobre el texto es una de sus entradas.

    `avisos`: todos los de la sociedad (para contar las constituciones anteriores). `tiene_domicilio`: función que dice si el aviso trae
    el domicilio de la sociedad; solo se llama si la respuesta del router depende de ello (parsear como constitución cuesta un LLM)."""
    regex = detect_document_type(clean_text(texto))
    anteriores = sum(1 for x in avisos if (x["fecha"], x["id"]) < (aviso["fecha"], aviso["id"]) and ASUNTOS_CONSTITUCION & set(x["asuntos"]))
    comun = dict(n_anteriores_constitucion=anteriores)
    con = derivar_tipo(regex, aviso["asuntos"], tiene_company_address=True, **comun)
    sin = derivar_tipo(regex, aviso["asuntos"], tiene_company_address=False, **comun)
    if con.tipo == sin.tipo:
        return con
    return derivar_tipo(regex, aviso["asuntos"], tiene_company_address=tiene_domicilio() if tiene_domicilio else None, **comun)
