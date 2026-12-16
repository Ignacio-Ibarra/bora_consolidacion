# bora_consolidacion — rama `enfoque_b`

Enfoque B: el LLM recibe el estado actual de la sociedad y los avisos nuevos, y devuelve el estado completo actualizado (lote de 1 o mayor). Las demás ramas: `enfoque_a`, `enfoque_c`; lo común está en `main`.

Laboratorio para probar la consolidación de la historia de avisos de una sociedad, al lado de `bora_explorer`.
Flujo: `bora_historia` (buscar la sociedad y sus avisos) → `bora_extractor` (texto de cada aviso) → LLM (estado consolidado, por lotes).

## Uso

```
cp .env.example .env      # completar GEMINI_API_KEY (el .env no se versiona)
uv sync
```

Abrir `notebooks/consolidar.ipynb` y elegir el kernel `.venv` de este proyecto. La notebook solo corre el flujo.

## Qué se edita

| Archivo | Qué es |
|---|---|
| `src/consolidacion/modelo.py` | Modelo Pydantic que devuelve el LLM. Docstrings y `description` de los campos llegan al LLM |
| `src/consolidacion/prompt.py` | System prompt y armado del mensaje de usuario |
| `src/consolidacion/config.py` | Modelo de Gemini por defecto, temperatura, rubros que entran, asuntos excluidos, precios por modelo |
| `src/consolidacion/historia.py` | Búsqueda en bora_historia y clasificación (entran / registro) |
| `src/consolidacion/textos.py` | Descarga de textos con cache en `data/` |
| `src/consolidacion/consolidar.py` | `consolidar(estado_previo, avisos_nuevos) → estado_nuevo`, por lotes |
| `src/consolidacion/vista.py` | Resumen legible y chequeos de persistencia entre pasos |

Los módulos se recargan solos (`%autoreload 2`): se edita el `.py` y se vuelve a correr la celda.

## Datos

`data/<empresa>/` guarda `textos.jsonl`, y por corrida `pasoK_prompt.txt` (el prompt exacto enviado), `pasoK_estado.json` y `resumen.json`.
Tiene datos de personas de avisos públicos: no se versiona (`data/` y `.env` están en `.gitignore`).
