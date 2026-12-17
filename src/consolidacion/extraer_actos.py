"""Enfoque A: extrae los ACTOS de cada aviso de modificación, uno por uno y sin estado (modelo en `actos.py`).

Cada aviso es una llamada independiente: el resultado se guarda en `carpeta/<etiqueta>/<id>.json` (validado y sin nulos) y la respuesta
cruda del LLM en `<id>.crudo.json`. Si ya existe, no se vuelve a pedir
(así se puede reintentar, paralelizar o corregir un solo aviso). `resumen.json` junta tokens y costo.
"""
import json
import time
from pathlib import Path
from typing import Optional

import httpx
from openai import OpenAI

from . import config
from .actos import Modificacion
from .prompt_actos import SYSTEM_PROMPT


def _normalizar(o):
    """Gemini (endpoint OpenAI) no acepta oneOf ni discriminator."""
    if isinstance(o, dict):
        return {("anyOf" if k == "oneOf" else k): _normalizar(v) for k, v in o.items() if k != "discriminator"}
    if isinstance(o, list):
        return [_normalizar(i) for i in o]
    return o


def esquema() -> dict:
    return _normalizar(Modificacion.model_json_schema())


def un_aviso(texto: str, cliente: Optional[OpenAI] = None, modelo: Optional[str] = None, temperatura: Optional[float] = None,
             max_tokens: Optional[int] = None) -> tuple[Modificacion, dict]:
    """Una llamada: devuelve (Modificacion, uso)."""
    cliente = cliente or OpenAI(base_url=config.BASE_URL, api_key=config.api_key(), http_client=httpx.Client(timeout=180.0))
    r = cliente.chat.completions.create(
        model=modelo or config.MODELO,
        temperature=config.TEMPERATURA if temperatura is None else temperatura,
        max_completion_tokens=max_tokens or config.MAX_TOKENS,
        messages=[{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": texto}],
        response_format={"type": "json_schema", "json_schema": {"name": "Modificacion", "schema": esquema(), "strict": False}},
    )
    crudo = r.choices[0].message.content or ""
    uso = {"tokens_in": r.usage.prompt_tokens, "tokens_out": r.usage.completion_tokens, "crudo": crudo}   # `crudo`: lo que devolvió el LLM, sin tocar
    return Modificacion.model_validate_json(crudo), uso


def correr(avisos: list[dict], carpeta: Path, etiqueta: Optional[str] = None, modelo: Optional[str] = None, temperatura: Optional[float] = None,
           max_tokens: Optional[int] = None, cliente: Optional[OpenAI] = None, rehacer: bool = False) -> dict:
    """`avisos`: dicts con `id` y `texto`. Devuelve {"resultados": {id: dict}, "usos": {id: uso}, "modelo", "tokens_in", "tokens_out", "costo_usd"}."""
    modelo = modelo or config.MODELO
    salida = Path(carpeta) / (etiqueta or f"actos_{modelo}")
    salida.mkdir(parents=True, exist_ok=True)
    cliente = cliente or OpenAI(base_url=config.BASE_URL, api_key=config.api_key(), http_client=httpx.Client(timeout=180.0))
    resultados, usos = {}, {}
    for a in avisos:
        f = salida / f"{a['id']}.json"
        if f.exists() and not rehacer:
            d = json.loads(f.read_text(encoding="utf-8"))
            resultados[a["id"]], usos[a["id"]] = d["resultado"], d["uso"]
            continue
        for intento in range(3):
            try:
                res, uso = un_aviso(a["texto"], cliente, modelo, temperatura, max_tokens)
                break
            except Exception as e:  # noqa: BLE001
                print(f"  reintento {a['id']}: {str(e)[:300]}")
                time.sleep(5)
        else:
            raise RuntimeError(f"El aviso {a['id']} falló 3 veces.")
        crudo = uso.pop("crudo", "")
        (salida / f"{a['id']}.crudo.json").write_text(crudo, encoding="utf-8")        # exactamente lo que devolvió el LLM
        resultados[a["id"]], usos[a["id"]] = res.model_dump(exclude_none=True), uso
        f.write_text(json.dumps({"resultado": resultados[a["id"]], "uso": uso}, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"{a['id']}: {uso['tokens_in']} in / {uso['tokens_out']} out  ({len(res.actos)} actos)")
    tin, tout = sum(u["tokens_in"] for u in usos.values()), sum(u["tokens_out"] for u in usos.values())
    precio = config.PRECIOS.get(modelo)
    costo = round(tin * precio[0] + tout * precio[1], 4) if precio else None
    res = {"resultados": resultados, "usos": usos, "modelo": modelo, "tokens_in": tin, "tokens_out": tout, "costo_usd": costo}
    (salida / "resumen.json").write_text(json.dumps({k: v for k, v in res.items() if k != "resultados"}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"TOTAL {modelo}: {tin} in / {tout} out  " + (f"US$ {costo}" if costo is not None else "(sin precio)"))
    return res
