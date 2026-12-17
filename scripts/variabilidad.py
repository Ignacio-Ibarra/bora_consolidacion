"""Mide cuánto cambia el estado final entre corridas del LLM (las modificaciones se extraen N veces; la constitución y los textos salen de la caché).

    uv run python scripts/variabilidad.py                       # todas las empresas con data/<empresa>/smoke/constitucion.json, 3 corridas
    uv run python scripts/variabilidad.py --corridas 5 dos_hache_s_r_l esquina_3_s_a

Compara los estados finales campo por campo: sede, objeto, plazo, cierre, sindicatura, capital, titulares (con cantidad), directivos.
Guarda `data/<empresa>/smoke/var<i>/` por corrida y `data/variabilidad.txt` con el informe.
"""
import argparse
import json
import re
import sys
import unicodedata
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))      # para importar `orquestacion` al correr el script

from bora_parser.preprocessing.classifier import detect_document_type  # noqa: E402
from bora_parser.preprocessing.cleaner import clean_text               # noqa: E402

from orquestacion import config, extraccion                            # noqa: E402
from consolidacion.traductor import consolidar                         # noqa: E402

CAMPOS = ("fecha_constitucion", "sede", "objeto", "plazo", "cierre", "sindicatura", "capital", "titulares", "directivos")


def _n(s) -> str:
    s = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode().lower()
    return " ".join(sorted(re.sub(r"[^a-z0-9 ]", " ", s).split()))


def resumen_estado(est) -> dict:
    def v(c):
        return (est.datos.get(c) or {}).get("valor")
    nom = lambda pid: _n(est.personas[pid]["name"])
    return {
        "fecha_constitucion": est.fecha_constitucion, "sede": _n(v("sede")), "objeto": _n(v("objeto")), "plazo": v("plazo_anios"), "cierre": v("cierre"),
        "sindicatura": v("sindicatura"), "capital": json.dumps(v("capital"), sort_keys=True),
        "titulares": sorted((nom(p), s.get("cantidad")) for p, s in est.socios.items()),
        "directivos": sorted((c["cargo"], nom(c["persona"])) for c in est.cargos),
    }


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("empresas", nargs="*")
    ap.add_argument("--corridas", type=int, default=3)
    a = ap.parse_args()
    empresas = a.empresas or sorted(p.parent.parent.name for p in config.DATA.glob("*/smoke/constitucion.json"))
    informe, inestables, total_campos, costo = [], {}, 0, 0.0
    for emp in empresas:
        base = config.DATA / emp
        textos = [json.loads(l) for l in (base / "textos.jsonl").read_text(encoding="utf-8").splitlines()]
        textos = [t for t in textos if t.get("ok") and t.get("texto")]
        const_id = next((t["id"] for t in textos if t["rubro"].upper().startswith(("CONTRATO", "CONSTITUCION"))
                         and detect_document_type(clean_text(t["texto"])) == "constitucion"), None)
        modifs = [t for t in textos if t["id"] != const_id]
        const_t = next(t for t in textos if t["id"] == const_id)
        const = {"aviso": const_id, "fecha": const_t["fecha"], "parsed": json.loads((base / "smoke" / "constitucion.json").read_text(encoding="utf-8"))}
        res = []
        for i in range(1, a.corridas + 1):
            # cada corrida tiene su carpeta: la caché de `extraccion` no mezcla corridas (se mide lo que devuelve el LLM cada vez)
            regs = [extraccion.extraer(t, emp.replace("_", " ").upper(), "modificacion", base / "smoke" / f"var{i}") for t in modifs]
            modelo = extraccion.version_actual("modificacion")["modelo"]
            costo += sum(extraccion.costo(modelo, r["tokens_in"], r["tokens_out"]) or 0 for r in regs)
            _, est = consolidar(const, [{"aviso": r["aviso"], "fecha": r["fecha"], "resultado": r["resultado"]} for r in regs])
            res.append((resumen_estado(est), len(est.advertencias)))
        informe.append(f"== {emp}  ({len(modifs)} modificaciones, {a.corridas} corridas)")
        for c in CAMPOS:
            vals = [x[0][c] for x in res]
            total_campos += 1
            if all(v == vals[0] for v in vals):
                continue
            inestables.setdefault(c, []).append(emp)
            informe.append(f"  DISTINTO {c}:")
            for i, v in enumerate(vals, 1):
                informe.append(f"     corrida {i}: {str(v)[:230]}")
        informe.append(f"  advertencias por corrida: {[x[1] for x in res]}")
    cierre = ["", f"RESUMEN: {sum(len(v) for v in inestables.values())} campos inestables de {total_campos} (empresa x campo)", *[f"  {c}: {', '.join(v)}" for c, v in inestables.items()],
              f"costo de las corridas: US$ {costo:.4f}"]
    texto = "\n".join(informe + cierre)
    (config.DATA / "variabilidad.txt").write_text(texto, encoding="utf-8")
    print(texto)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
