"""Extrae los datos de un aviso con bora_parser, UNA vez: lo ya parseado se lee de disco y no se vuelve a pedir al LLM.

Cada aviso se guarda en `carpeta/<id>.json` con el tipo con que se parseó, el modelo, el hash del prompt de ese tipo y los tokens, para saber
qué versión del parseo es. Si cambia el modelo o el prompt, lo guardado se REPORTA como desactualizado pero no se reparsea solo: eso se
decide con `rehacer=True`. Es el equivalente de laboratorio de lo que hace `archive.db` en bora_pipeline.
"""
import hashlib
import json
import time
from pathlib import Path
from typing import Optional

from bora_parser import parse_document
from bora_parser.parsing.llm.config import load_config

from . import config

_PROMPTS = {
    "constitucion": load_config.load_system_prompt,
    "rectificacion": load_config.load_system_prompt_rectificacion,
    "modificacion": load_config.load_system_prompt_modificacion,
}


def version_actual(doc_type: str, provider: str = config.PROVIDER, rectifica: Optional[str] = None) -> dict:
    """Con qué se parsearía hoy: modelo y hash del prompt del tipo."""
    prompt = (load_config.load_system_prompt_rectificacion_modificacion if doc_type == "rectificacion" and rectifica == "modificacion" else _PROMPTS[doc_type])()
    return {"modelo": load_config.load_initial_model_config(provider)["model"], "prompt_sha": hashlib.sha256(prompt.encode("utf-8")).hexdigest()[:12]}


def costo(modelo: str, tokens_in: int, tokens_out: int) -> Optional[float]:
    precio = config.PRECIOS.get(modelo)
    return round(tokens_in * precio[0] + tokens_out * precio[1], 5) if precio else None


def _metadata(aviso: dict, empresa: str) -> dict:
    anio, mes, dia = aviso["fecha"].split("-")
    fecha = f"{dia}/{mes}/{anio}"
    return {"titulo_aviso": empresa, "cuerpo_aviso": aviso["texto"],
            "url_metadata": {"url": aviso["url"], "id_aviso": aviso["id"], "fecha_aviso": fecha},
            "json_metadata": {"rubro": aviso["rubro"], "fecha_desde": fecha, "fecha_hasta": fecha}}


def extraer(aviso: dict, empresa: str, doc_type: str, carpeta: Path, rehacer: bool = False, provider: str = config.PROVIDER,
            rectifica: Optional[str] = None) -> dict:
    """Devuelve el registro guardado del aviso: {aviso, doc_type, modelo, prompt_sha, tokens_in, tokens_out, resultado}.
    `resultado` es lo que extrajo el parser (`data`), listo para el traductor.
    `rectifica` (solo para doc_type="rectificacion"): el aviso corregido, rubro de constitución o "modificacion"; decide la forma de `cambios`."""
    carpeta.mkdir(parents=True, exist_ok=True)
    f = carpeta / f"{aviso['id']}.json"
    if f.exists() and not rehacer:
        guardado = json.loads(f.read_text(encoding="utf-8"))
        if guardado["doc_type"] == doc_type and guardado.get("rectifica") == rectifica:
            return guardado
    for intento in range(3):
        try:
            salida = parse_document(_metadata(aviso, empresa), provider=provider, doc_type=doc_type, rectifica=rectifica)
            break
        except Exception as e:  # noqa: BLE001
            print(f"  reintento {aviso['id']}: {str(e)[:300]}")
            time.sleep(5)
    else:
        raise RuntimeError(f"El aviso {aviso['id']} falló 3 veces.")
    datos = salida.result.data
    # constitución: con los nulos (como la leía el traductor); modificación: sin ellos
    resultado = datos.model_dump() if doc_type == "constitucion" else datos.model_dump(exclude_none=True)
    registro = {"aviso": aviso["id"], "fecha": aviso["fecha"], "doc_type": doc_type, "rectifica": rectifica, **version_actual(doc_type, provider, rectifica),
                "tokens_in": salida.tokens_in, "tokens_out": salida.tokens_out, "resultado": resultado}
    f.write_text(json.dumps(registro, ensure_ascii=False, indent=1), encoding="utf-8")
    return registro


def desactualizados(registros: list[dict], provider: str = config.PROVIDER) -> list[str]:
    """Ids de avisos guardados con otro modelo o con otro prompt que los de hoy (no se reparsean solos)."""
    return [r["aviso"] for r in registros if {k: r.get(k) for k in ("modelo", "prompt_sha")} != version_actual(r["doc_type"], provider, r.get("rectifica"))]
