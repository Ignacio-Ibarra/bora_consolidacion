"""Paso 3: consolidar(estado_previo, avisos_nuevos) -> estado_nuevo, encadenado por lotes.

Guarda en `carpeta/<etiqueta>/`: el prompt exacto de cada paso (`pasoK_prompt.txt`), el estado tras cada paso
(`pasoK_estado.json`) y `resumen.json` con tokens y costo.
"""
import json
import time
from pathlib import Path
from typing import Optional

import httpx
from openai import OpenAI

from . import config
from .modelo import EmpresaConsolidada
from .prompt import SYSTEM_PROMPT, armar_mensaje_usuario


def _normalizar(o):
    """Gemini (endpoint OpenAI) no acepta oneOf ni discriminator."""
    if isinstance(o, dict):
        return {("anyOf" if k == "oneOf" else k): _normalizar(v) for k, v in o.items() if k != "discriminator"}
    if isinstance(o, list):
        return [_normalizar(i) for i in o]
    return o


def _config_esquema(tipo: Optional[str]):
    """(clase del estado, system prompt). tipo None = modelo propio con ids y fuente; "SRL" / "SA" = forma de bora_parser."""
    if tipo is None:
        return EmpresaConsolidada, SYSTEM_PROMPT
    from . import modelo_parser, prompt_parser
    return modelo_parser.ESTADOS[tipo], prompt_parser.SYSTEM_PROMPT


def esquema(tipo: Optional[str] = None) -> dict:
    return _normalizar(_config_esquema(tipo)[0].model_json_schema())


def lotes(avisos: list[dict], por_lote: int) -> list[list[dict]]:
    ordenados = sorted(avisos, key=lambda a: (a["fecha"], a["id"]))
    return [ordenados[i:i + por_lote] for i in range(0, len(ordenados), por_lote)]


def un_paso(estado: Optional[dict], lote: list[dict], cliente: Optional[OpenAI] = None, modelo: Optional[str] = None,
            temperatura: Optional[float] = None, max_tokens: Optional[int] = None, tipo: Optional[str] = None) -> tuple[dict, dict]:
    """Una llamada al LLM. Devuelve (estado_nuevo, uso). `modelo`, `temperatura` y `max_tokens` pisan los de config."""
    clase, system = _config_esquema(tipo)
    cliente = cliente or OpenAI(base_url=config.BASE_URL, api_key=config.api_key(), http_client=httpx.Client(timeout=180.0))
    r = cliente.chat.completions.create(
        model=modelo or config.MODELO,
        temperature=config.TEMPERATURA if temperatura is None else temperatura,
        max_completion_tokens=max_tokens or config.MAX_TOKENS,
        messages=[{"role": "system", "content": system},
                  {"role": "user", "content": armar_mensaje_usuario(estado, lote)}],
        response_format={"type": "json_schema", "json_schema": {"name": "EmpresaConsolidada", "schema": esquema(tipo), "strict": False}},
    )
    nuevo = json.loads(clase.model_validate_json(r.choices[0].message.content or "").model_dump_json())
    return nuevo, {"tokens_in": r.usage.prompt_tokens, "tokens_out": r.usage.completion_tokens}


def correr(avisos: list[dict], por_lote: int, carpeta: Path, etiqueta: Optional[str] = None, estado_inicial: Optional[dict] = None,
           modelo: Optional[str] = None, temperatura: Optional[float] = None, max_tokens: Optional[int] = None,
           tipo: Optional[str] = None) -> dict:
    """Encadena los pasos. `avisos` traen `texto`. Devuelve {"estado", "modelo", "pasos", "tokens_in", "tokens_out", "costo_usd"}.

    `modelo` (por ejemplo "gemini-2.5-flash"), `temperatura` y `max_tokens` pisan los valores de config.
    `tipo`: None usa el modelo propio (personas con id, fuente, avisos_aplicados); "SRL" o "SA" usan la forma de bora_parser
    (modelo_parser.py), donde el LLM solo devuelve el estado y el programa lleva los avisos aplicados (`avisos_aplicados` en el resultado).
    Si no se da `etiqueta`, la carpeta de salida es `lote<N>_<modelo>`, para no pisar corridas con otro modelo.
    """
    modelo = modelo or config.MODELO
    salida = carpeta / (etiqueta or f"lote{por_lote}_{modelo}")
    salida.mkdir(parents=True, exist_ok=True)
    for viejo in salida.glob("paso*"):      # una corrida anterior con más pasos dejaría archivos que se mezclarían con esta
        viejo.unlink()
    cliente = OpenAI(base_url=config.BASE_URL, api_key=config.api_key(), http_client=httpx.Client(timeout=180.0))
    estado, pasos, aplicados = estado_inicial, [], []
    clase, system = _config_esquema(tipo)
    partes = lotes(avisos, por_lote)
    for k, lote in enumerate(partes, 1):
        (salida / f"paso{k}_prompt.txt").write_text(
            "##### SYSTEM\n" + system + "\n\n##### USER\n" + armar_mensaje_usuario(estado, lote), encoding="utf-8")
        for intento in range(3):
            try:
                estado, uso = un_paso(estado, lote, cliente, modelo, temperatura, max_tokens, tipo)
                break
            except Exception as e:  # noqa: BLE001
                print(f"  reintento paso {k}: {str(e)[:600]}")
                time.sleep(5)
        else:
            raise RuntimeError(f"El paso {k} falló 3 veces.")
        aplicados += [{"aviso": a["id"], "rubro": a["rubro"], "fecha_publicacion": a["fecha"], "paso": k} for a in lote]
        (salida / f"paso{k}_avisos.json").write_text(json.dumps(aplicados, ensure_ascii=False, indent=1), encoding="utf-8")
        (salida / f"paso{k}_estado.json").write_text(json.dumps(estado, ensure_ascii=False, indent=1), encoding="utf-8")
        pasos.append({"paso": k, "avisos": [a["id"] for a in lote], **uso})
        print(f"paso {k}/{len(partes)}: {[a['id'] for a in lote]}  {uso['tokens_in']} in / {uso['tokens_out']} out")
    tin, tout = sum(p["tokens_in"] for p in pasos), sum(p["tokens_out"] for p in pasos)
    precio = config.PRECIOS.get(modelo)
    costo = round(tin * precio[0] + tout * precio[1], 4) if precio else None
    res = {"estado": estado, "avisos_aplicados": aplicados, "modelo": modelo, "pasos": pasos, "tokens_in": tin, "tokens_out": tout, "costo_usd": costo}
    (salida / "resumen.json").write_text(json.dumps({k: v for k, v in res.items() if k != "estado"}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"TOTAL {modelo}: {tin} in / {tout} out  " + (f"US$ {costo}" if costo is not None else "(sin precio en config.PRECIOS)"))
    return res
