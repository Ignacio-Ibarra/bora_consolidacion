# bora_consolidacion

Laboratorio para consolidar la historia de avisos de una sociedad del BORA, al lado de `bora_explorer`.

`main` tiene solo lo común a todos los enfoques:

- `src/consolidacion/config.py`: modelo de Gemini, precios, rubros y asuntos que entran.
- `src/consolidacion/historia.py`: búsqueda de la sociedad en `bora_historia` y clasificación de avisos (entran / registro).
- `src/consolidacion/textos.py`: descarga del texto de cada aviso con `bora_extractor`, con cache en `data/`.

## Enfoques (una rama por enfoque)

| Rama | Enfoque | Estado |
|---|---|---|
| `enfoque_a` | Parsear cada aviso y consolidar por programa | no desarrollado |
| `enfoque_b` | El LLM consolida: recibe el estado actual y los avisos nuevos y devuelve el estado completo (lote de 1 o mayor) | desarrollado |
| `enfoque_c` | El LLM devuelve operaciones sobre un estado que guarda el programa | por desarrollar |

Lo que quede como definitivo se pasa a `main`. La comparación de los enfoques está en `docs/empresas.md`, sección 18, del repo `bora_explorer`.

## Uso

```
cp .env.example .env      # completar GEMINI_API_KEY (el .env no se versiona)
uv sync
```

`data/` (textos y estados) tiene datos de personas de avisos públicos: no se versiona.
