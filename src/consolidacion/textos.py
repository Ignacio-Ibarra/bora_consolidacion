"""Paso 2: bajar el texto de cada aviso con bora_extractor (sin LLM), con cache en disco."""
import json
import re
import time
from pathlib import Path

from bora_extractor import extract_document

from . import config


def carpeta_empresa(nombre: str) -> Path:
    c = config.DATA / re.sub(r"[^A-Za-z0-9]+", "_", nombre).strip("_").lower()
    c.mkdir(parents=True, exist_ok=True)
    return c


def bajar(avisos: list[dict], carpeta: Path, pausa: float = 1.0) -> list[dict]:
    """Devuelve los avisos con `texto`. Lo ya bajado se lee de `carpeta/textos.jsonl` y no se vuelve a pedir."""
    archivo = carpeta / "textos.jsonl"
    hechos = {}
    if archivo.exists():
        for linea in archivo.read_text(encoding="utf-8").splitlines():
            r = json.loads(linea)
            if r.get("ok"):
                hechos[r["id"]] = r
    with archivo.open("a", encoding="utf-8") as out:
        for a in avisos:
            if a["id"] in hechos:
                continue
            anio, mes, dia = a["fecha"].split("-")
            filtro = {"rubro": [a["rubro"]], "fecha_desde": f"{dia}/{mes}/{anio}", "fecha_hasta": f"{dia}/{mes}/{anio}"}
            rec = {**a, "ok": False}
            for intento in range(4):
                try:
                    r = extract_document(a["url"], filtro)
                    rec = {**a, "ok": True, "texto": r.get("cuerpo_aviso", "")}
                    break
                except Exception as e:  # noqa: BLE001
                    rec["error"] = f"{type(e).__name__}: {e}"[:300]
                    if not any(x in str(e) for x in ("429", "Timeout", "timed out", "HTTPSConn")):
                        break
                    time.sleep(30 * (intento + 1))
            out.write(json.dumps(rec, ensure_ascii=False) + "\n")
            out.flush()
            if rec["ok"]:
                hechos[a["id"]] = rec
            time.sleep(pausa)
    return [hechos[a["id"]] for a in avisos if a["id"] in hechos]
