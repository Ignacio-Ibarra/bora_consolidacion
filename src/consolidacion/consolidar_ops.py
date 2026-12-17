"""Enfoque C: ciclo de consolidación por operaciones.

Por cada lote: vista compacta del estado -> LLM -> operaciones -> Registro -> estado reconstruido desde cero.
Guarda en `carpeta/<etiqueta>/`: el prompt exacto de cada paso (`pasoK_prompt.txt`), la respuesta del LLM (`pasoK_respuesta.json`),
el estado (`pasoK_estado.json`), el registro de operaciones (`registro.json`) y `resumen.json` con tokens y costo.
"""
import json
import time
from pathlib import Path
from typing import Optional

import httpx
from openai import OpenAI

from . import config
from .ops import Registro, Respuesta, reproducir, vista_compacta
from .prompt_ops import SYSTEM_PROMPT, armar_mensaje_usuario, numero_publicacion


def _normalizar(o):
    """Gemini (endpoint OpenAI) no acepta oneOf ni discriminator."""
    if isinstance(o, dict):
        return {("anyOf" if k == "oneOf" else k): _normalizar(v) for k, v in o.items() if k != "discriminator"}
    if isinstance(o, list):
        return [_normalizar(i) for i in o]
    return o


def esquema() -> dict:
    return _normalizar(Respuesta.model_json_schema())


def lotes(avisos: list[dict], por_lote: int) -> list[list[dict]]:
    ordenados = sorted(avisos, key=lambda a: (a["fecha"], a["id"]))
    return [ordenados[i:i + por_lote] for i in range(0, len(ordenados), por_lote)]


def un_paso(vista: Optional[str], aplicados: list[dict], lote: list[dict], cliente: Optional[OpenAI] = None, modelo: Optional[str] = None,
            temperatura: Optional[float] = None, max_tokens: Optional[int] = None) -> tuple[Respuesta, dict]:
    """Una llamada al LLM. Devuelve (Respuesta, uso)."""
    cliente = cliente or OpenAI(base_url=config.BASE_URL, api_key=config.api_key(), http_client=httpx.Client(timeout=180.0))
    r = cliente.chat.completions.create(
        model=modelo or config.MODELO,
        temperature=config.TEMPERATURA if temperatura is None else temperatura,
        max_completion_tokens=max_tokens or config.MAX_TOKENS,
        messages=[{"role": "system", "content": SYSTEM_PROMPT},
                  {"role": "user", "content": armar_mensaje_usuario(vista, aplicados, lote)}],
        response_format={"type": "json_schema", "json_schema": {"name": "Respuesta", "schema": esquema(), "strict": False}},
    )
    resp = Respuesta.model_validate_json(r.choices[0].message.content or "")
    return resp, {"tokens_in": r.usage.prompt_tokens, "tokens_out": r.usage.completion_tokens}


def correr(avisos: list[dict], por_lote: int, carpeta: Path, etiqueta: Optional[str] = None, modelo: Optional[str] = None,
           temperatura: Optional[float] = None, max_tokens: Optional[int] = None, cliente: Optional[OpenAI] = None) -> dict:
    """Encadena los pasos. `avisos` traen id, fecha (publicación, YYYY-MM-DD), rubro y texto.

    Devuelve {"estado" (ops.Estado), "registro" (ops.Registro), "estados" (uno por paso), "avisos_aplicados", "modelo", "pasos",
    "tokens_in", "tokens_out", "costo_usd"}.
    """
    modelo = modelo or config.MODELO
    salida = Path(carpeta) / (etiqueta or f"ops_lote{por_lote}_{modelo}")
    salida.mkdir(parents=True, exist_ok=True)
    for viejo in salida.glob("paso*"):          # una corrida anterior con más pasos dejaría archivos que se mezclarían con esta
        viejo.unlink()
    cliente = cliente or OpenAI(base_url=config.BASE_URL, api_key=config.api_key(), http_client=httpx.Client(timeout=180.0))
    registro, aplicados, estados, pasos = Registro(), [], [], []
    fechas = {a["id"]: a["fecha"] for a in avisos}
    partes = lotes(avisos, por_lote)
    for k, lote in enumerate(partes, 1):
        vista = vista_compacta(reproducir(registro)) if registro.ops else None
        (salida / f"paso{k}_prompt.txt").write_text(
            "##### SYSTEM\n" + SYSTEM_PROMPT + "\n\n##### USER\n" + armar_mensaje_usuario(vista, aplicados, lote), encoding="utf-8")
        for intento in range(3):
            try:
                resp, uso = un_paso(vista, aplicados, lote, cliente, modelo, temperatura, max_tokens)
                break
            except Exception as e:  # noqa: BLE001
                print(f"  reintento paso {k}: {str(e)[:300]}")
                time.sleep(5)
        else:
            raise RuntimeError(f"El paso {k} falló 3 veces.")
        (salida / f"paso{k}_respuesta.json").write_text(resp.model_dump_json(indent=1, exclude_none=True), encoding="utf-8")
        registro.agregar(resp, fechas)
        aplicados += [{"id": a["id"], "fecha": a["fecha"], "rubro": a["rubro"], "nro": numero_publicacion(a["texto"]), "paso": k} for a in lote]
        estado = reproducir(registro)
        estados.append(estado)
        (salida / f"paso{k}_estado.json").write_text(json.dumps(estado.a_dict(), ensure_ascii=False, indent=1), encoding="utf-8")
        (salida / f"paso{k}_avisos.json").write_text(json.dumps(aplicados, ensure_ascii=False, indent=1), encoding="utf-8")
        (salida / "registro.json").write_text(json.dumps({"personas": registro.personas, "ops": registro.ops, "advertencias": registro.advertencias},
                                                         ensure_ascii=False, indent=1), encoding="utf-8")
        pasos.append({"paso": k, "avisos": [a["id"] for a in lote], "operaciones": len(resp.operaciones), **uso})
        print(f"paso {k}/{len(partes)}: {[a['id'] for a in lote]}  {uso['tokens_in']} in / {uso['tokens_out']} out  ({len(resp.operaciones)} operaciones)")
    tin, tout = sum(p["tokens_in"] for p in pasos), sum(p["tokens_out"] for p in pasos)
    precio = config.PRECIOS.get(modelo)
    costo = round(tin * precio[0] + tout * precio[1], 4) if precio else None
    res = {"estado": estados[-1] if estados else None, "registro": registro, "estados": estados, "avisos_aplicados": aplicados,
           "modelo": modelo, "pasos": pasos, "tokens_in": tin, "tokens_out": tout, "costo_usd": costo}
    (salida / "resumen.json").write_text(json.dumps({k: v for k, v in res.items() if k not in ("estado", "registro", "estados")},
                                                    ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"TOTAL {modelo}: {tin} in / {tout} out  " + (f"US$ {costo}" if costo is not None else "(sin precio en config.PRECIOS)"))
    return res
