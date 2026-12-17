"""Rectificaciones y complementos: se aplican al aviso que corrigen ANTES de consolidar (el "aviso efectivo", docs/empresas.md 17.5, paso 1).

Una rectificación no cuenta un hecho nuevo de la sociedad: corrige o completa lo que dijo otro aviso. Por eso no se traduce a operaciones nuevas.
- Si corrige una CONSTITUCIÓN: `cambios` tiene la forma de la constitución (parcial) y se superpone a sus datos (`aplicar_a_constitucion`).
- Si corrige una MODIFICACIÓN: `cambios` tiene la forma de una modificación (actos) y sus operaciones reemplazan a las equivalentes del aviso
  corregido (`reemplazar_ops`).
El aviso corregido se encuentra por el número que cita la rectificación (`rectifica_nro_aviso_interno`) y que es el `nro_aviso_interno` del corregido.
"""
import copy
import re
from typing import Optional

_NRO = re.compile(r"(\d{3,6})\s*/\s*(\d{4}|\d{2})(?!\d)")
_LISTAS_PERSONAS = ("partners", "gerentes", "directors", "administrators")


def nro_normalizado(valor: Optional[str]) -> Optional[str]:
    """'149041/2011', ' 52146 / 16 ' -> '149041/11', '52146/16'. None si no tiene esa forma."""
    m = _NRO.search(valor or "")
    return f"{int(m.group(1))}/{m.group(2)[-2:]}" if m else None


def _vacio(v) -> bool:
    return v is None or v == [] or v == {}


def _mismo(a: dict, b: dict, nombres_compatibles) -> bool:
    docs_a = {x for x in (a.get("dni"), a.get("cuit")) if x}
    docs_b = {x for x in (b.get("dni"), b.get("cuit")) if x}
    if docs_a and docs_b:
        return bool(docs_a & docs_b)
    return nombres_compatibles(a.get("name") or "", b.get("name") or "")


def aplicar_a_constitucion(parsed: dict, cambios: dict, nombres_compatibles) -> tuple[dict, list[str]]:
    """Devuelve (constitución corregida, advertencias). No modifica `parsed`.

    Lo que viene vacío en `cambios` (null, lista o dict vacío) significa "no se corrige", no "queda sin nada".
    Las listas de personas se superponen persona por persona (por documento o por nombre compatible): solo se pisan los datos que la rectificación trae."""
    nuevo, avisos = copy.deepcopy(parsed), []
    for clave, valor in cambios.items():
        if clave == "nro_aviso_interno" or _vacio(valor):
            continue
        if clave in _LISTAS_PERSONAS:
            actuales = nuevo.setdefault(clave, [])
            for p in valor:
                for existente in actuales:
                    if _mismo(existente, p, nombres_compatibles):
                        existente.update({k: v for k, v in p.items() if not _vacio(v)})
                        break
                else:
                    actuales.append(copy.deepcopy(p))
                    avisos.append(f"la rectificación corrige a '{p.get('name')}' en {clave}, que no figuraba en el aviso corregido; se la agregó")
        elif isinstance(valor, dict) and isinstance(nuevo.get(clave), dict):
            nuevo[clave].update({k: v for k, v in valor.items() if not _vacio(v)})
        else:
            nuevo[clave] = copy.deepcopy(valor)
    return nuevo, avisos


def _clave(op: dict):
    """Qué identifica a una operación dentro de su aviso, para saber cuál reemplaza una rectificación."""
    t = op["op"]
    if t == "ceder":
        return (t, op.get("de"), op.get("a"))
    if t in ("designar", "cesar"):
        return (t, op.get("persona"), op.get("cargo") or "")
    if t in ("suscribir", "domicilio_real", "domicilio_especial"):
        return (t, op.get("persona"))
    return (t,)


def reemplazar_ops(del_corregido: list[dict], de_rectificacion: list[dict], aviso_rectificacion: str) -> tuple[list[dict], list[dict], list[str]]:
    """Devuelve (operaciones del aviso corregido ya con los reemplazos, operaciones de la rectificación que no reemplazaron nada, advertencias).

    Cada operación de la rectificación reemplaza a la equivalente del aviso corregido. Si la rectificación no trae fecha de acto, conserva la de la que reemplaza.
    Las notas no reemplazan nada. Una operación sin equivalente se agrega como nueva, con una advertencia."""
    resultado, sobrantes, avisos = list(del_corregido), [], []
    for op in de_rectificacion:
        if op["op"] == "nota":
            sobrantes.append(op)
            continue
        i = next((i for i, v in enumerate(resultado) if _clave(v) == _clave(op) and v.get("rectificada_por") is None), None)
        if i is None:
            sobrantes.append(op)
            avisos.append(f"{aviso_rectificacion}: la rectificación trae una operación ({op['op']}) sin equivalente en el aviso corregido; se agrega como nueva")
            continue
        viejo = resultado[i]
        if "fecha_acto" not in op and "fecha_acto" in viejo:
            op["fecha_acto"] = viejo["fecha_acto"]
        op["reemplaza_a"] = viejo["aviso"]
        resultado[i] = op
    return resultado, sobrantes, avisos
