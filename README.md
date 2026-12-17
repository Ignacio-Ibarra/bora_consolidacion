# bora_consolidacion

Arma el **estado de una sociedad** (y su **estado a una fecha**) a partir de los avisos del BORA que ya fueron parseados.

Un aviso del Boletín Oficial cuenta solo lo que pasó ese día: una designación de gerente, una cesión de cuotas, un cambio de sede. Para saber
quiénes son hoy los titulares y directivos de una empresa, dónde está su sede o cuál es su objeto, hay que **juntar todos sus avisos, ordenarlos por la
fecha del acto y aplicarlos uno tras otro**. Eso hace este repo. Es el núcleo de la consolidación descrita en `docs/empresas.md` (repo `bora_explorer`,
secciones 7, 17.5 y 18).

## Qué es y qué no es

- **Es** un paquete Python (`consolidacion`) **determinístico**: sin LLM, sin red, sin base de datos y **sin dependencias**. Recibe datos ya
  parseados y devuelve un estado. Recalcularlo no cuesta nada, así que se puede rehacer cada vez que cambie un parseo o una corrección.
- **No** busca avisos, ni baja textos, ni decide de qué tipo es cada aviso, ni llama al LLM. Eso lo hacen `bora_historia` (lista de avisos y router de
  tipo), `bora_extractor` (texto) y `bora_parser` (extracción), orquestados por `bora_pipeline`. Parsear un aviso se paga una vez y se guarda; esta
  librería se alimenta de lo guardado.

```
bora_historia ─► tipo de cada aviso ─► bora_parser ─► datos parseados por aviso   (lo guarda quien orquesta: archive.db)
                                                              │
                                                              ▼
                                  consolidacion:  traductor ─► reductor ─► estado / estado a una fecha
```

## Qué hay en el paquete

| Módulo | Qué hace |
|---|---|
| `traductor.py` | Pasa los datos parseados a **operaciones** (`constituir`, `suscribir`, `ceder`, `designar`, `cesar`, `cambiar_sede`, ...) y resuelve la **identidad de las personas**: por DNI, por CUIT (que contiene el DNI) y, si no hay documento, por nombre compatible (orden libre, iniciales, el más corto contenido en el más largo, mínimo dos palabras). Los nombres ambiguos crean una persona marcada y una advertencia; con documentos distintos son personas distintas. Normaliza fechas, cierres de ejercicio y cargos. |
| `reductor.py` | Reconstruye el estado **desde cero** aplicando las operaciones ordenadas por fecha del acto (no de publicación). Un aviso publicado tarde con un acto viejo cae en su lugar. `reproducir(registro, hasta=fecha)` da el estado a esa fecha. Guarda los domicilios reales y especiales de cada persona con su historia, y las advertencias cuando algo no cierra (por ejemplo, una cesión de más cuotas de las que tenía el cedente). |

Vistas: `ficha(estado)` (constitución, sede, objeto, titulares y directivos con documento y domicilios) y `linea_de_tiempo(estado)` (la historia por fecha de acto).

## Uso

```python
from consolidacion.traductor import consolidar
from consolidacion.reductor import ficha, linea_de_tiempo, reproducir

constitucion = {"aviso": "A100", "fecha": "2016-07-26", "parsed": {...}}     # dump de ParsedDataContratoSRL / ParsedDataConstSA / ParsedDataConstSAS
modificaciones = [
    {"aviso": "A200", "fecha": "2017-11-23", "resultado": {"actos": [...]}},  # dump de ParsedDataModificacion (sin nulos), uno por aviso
]
registro, estado = consolidar(constitucion, modificaciones)
print(ficha(estado))
print(ficha(reproducir(registro, hasta="2018-01-01")))                         # el estado a una fecha
```

`fecha` es la de **publicación** del aviso (`YYYY-MM-DD`); la del acto sale de los datos, y si falta se usa la de publicación. La constitución puede
ser `None` si no está en la historia: el estado parte de cero.

### El contrato de entrada

El traductor lee dicts con la forma de los modelos de `bora_parser` y **no los importa**: si `bora_parser` renombra un campo, el traductor no falla al
importar sino al usarlo. Por eso `tests/test_traductor.py` trae ejemplos sintéticos de cada forma. Si cambia un schema, hay que revisar esos tests.
Las claves que lee de la constitución: `incorporation_date`, `company_address`, `corporate_purpose`, `capital`, `duration_years`, `fiscal_year_close`,
`has_sindicatura`/`has_fiscalizacion`, `partners`, y `gerentes` (SRL), `directors` (SA) o `administrators` (SAS). Las de una modificación están en el
modelo `ParsedDataModificacion` (`bora_parser/schemas/modificacion/model.py`): `actos` con designaciones, ceses, cesiones, capital, sede, objeto, plazo,
cierre de ejercicio, sindicatura, `directorio_completo` y `composicion_declarada`.

## Tests

```
uv sync
uv run pytest
```

Con datos **sintéticos** (personas y empresas inventadas). No usan red ni claves. Los datos reales de personas no se versionan (`data/` está en `.gitignore`).

## `scripts/` y el grupo `orquestacion`: probar el flujo real

El paquete no puede, por diseño, buscar una empresa ni parsear avisos. Para **probarlo contra una empresa real** hace falta alguien que lo haga, y esa es la
función de `scripts/`: un **orquestador de laboratorio** que hace lo que en producción hará el modo `empresa` de `bora_pipeline` (todavía no construido).
No forma parte del paquete ni se instala con él.

Sus dependencias (`bora-historia`, `bora-extractor`, `bora-parser`, `python-dotenv`) están en un **grupo de dependencias opcional**, separado de las del
paquete, que por eso queda sin ninguna:

```
uv sync --group orquestacion        # trae esas librerías (desde git) además de pytest
cp .env.example .env                # completar GEMINI_API_KEY; el .env no se versiona
```

Gastan tokens y consultan el BORA:

```
uv run python scripts/smoke_test.py --cuit 30123456789                  # o --nombre "ACME S.R.L."; --id-aviso A12345 resuelve homónimos
uv run python scripts/smoke_test.py --cuit 30123456789 --a-fecha 2018-01-01
uv run python scripts/variabilidad.py --corridas 3 dos_hache_s_r_l      # cuánto cambia el estado final entre corridas del LLM
```

El `smoke_test` hace: historia (timeline) → **router de `bora_historia`** (tipo de cada aviso) → textos (`bora_extractor`) → `parse_document(doc_type=…)` de
`bora_parser` → traductor → reductor, e imprime la ficha y la línea de tiempo. Todo queda en `data/<empresa>/smoke/`:

- `parseados/<aviso>.json`: lo que extrajo el parser, con el **modelo y el hash del prompt** con que se parseó. **Lo ya parseado no se vuelve a pedir al LLM.**
  Si cambió el modelo o el prompt, el script avisa que hay avisos desactualizados pero no los reparsea solo; para eso, `--rehacer`.
- `tipos.txt`: el tipo que decidió el router para cada aviso y por qué. `avisos.txt`, `vista.txt` y `registro.json`: el texto de cada aviso con lo extraído, el
  resultado final y las operaciones.

Módulos de apoyo en `scripts/orquestacion/`: `historia.py` (búsqueda y tipo de aviso), `textos.py` (descarga con caché), `extraccion.py` (parseo
con caché por aviso) y `config.py` (precios, rubros que entran).

**Provisorio:** las rectificaciones y complementos se extraen hoy con el tipo `modificacion` (`RECTIFICACIONES_COMO_MODIFICACION` en `config.py`), porque el
traductor lee actos y todavía no sabe aplicar un `Rectificacion[...]` al aviso que corrige. Ver `docs/empresas.md`, 17.4 y 17.5.

## Qué falta

- **Rectificaciones y complementos** como tales: aplicarlos al aviso que corrigen (resolviendo `rectifica_nro_aviso_interno`).
- **Titulares sin foto:** sin un aviso que declare la composición, los fundadores siguen figurando desde la constitución y las tenencias pueden quedar
  desconocidas. Está sin decidir una marca de "vigencia no confirmada".
- **Directivos sin documento:** los avisos de modificación casi nunca traen DNI o CUIT de quien se designa.
- **No probado:** constituciones SAS, avisos `H` (PDF sin texto), homónimos reales y rectificaciones de una modificación.
- **Versión del parseo:** quien guarde los resultados (hoy `scripts/`, mañana `archive.db`) debería registrar modelo, schema y prompt, para decidir qué reparsear.

Las mediciones (contra el gold, estabilidad entre corridas, costo por aviso) y el comparativo con los enfoques descartados están en
`docs/empresas.md`, sección 18, de `bora_explorer`. Los enfoques B y C (el LLM consolida o devuelve operaciones) se midieron y se descartaron; quedan
en los tags `archivo/enfoque_b` y `archivo/enfoque_c`.
