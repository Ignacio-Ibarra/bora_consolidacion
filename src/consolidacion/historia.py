"""Paso 1: buscar la sociedad en bora_historia y clasificar sus avisos."""
from dataclasses import dataclass, field
from typing import Optional

from bora_historia import Estado, TimelineClient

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
