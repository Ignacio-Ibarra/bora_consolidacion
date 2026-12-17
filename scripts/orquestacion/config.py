"""Configuración de los scripts de laboratorio. Las claves (GEMINI_API_KEY, etc.) se leen del .env de la raíz del proyecto."""
from pathlib import Path

from dotenv import load_dotenv

RAIZ = Path(__file__).resolve().parents[2]
load_dotenv(RAIZ / ".env")

DATA = RAIZ / "data"                      # caché de textos y de avisos parseados (no se versiona)
PROVIDER = "gemini"                       # provider de bora_parser (el modelo sale de su parser_config.yaml)

# Precios en US$ por token (entrada, salida), para calcular el costo. Si el modelo no está, el costo queda en None.
PRECIOS = {
    "gemini-3.1-flash-lite": (0.25e-6, 1.50e-6),
    "gemini-3.1-pro-preview": (2.00e-6, 12.00e-6),
}

# Qué avisos entran. El resto es "registro": se muestra pero no se baja el texto.
# Se compara con el rubro en mayúsculas y por prefijo.
RUBROS_ENTRADA = (
    "CONTRATO SRL", "CONSTITUCION SA", "CONSTITUCION",          # constitución
    "MODIFICACIONES SRL", "REFORMA SA", "AVISOS COMERCIALES",   # modificación
)
# Asuntos (del timeline, en mayúsculas) que mandan un aviso a "registro" aunque su rubro entre. Las obligaciones negociables son
# AVISOS COMERCIALES pero no cambian nada de la sociedad y transcriben un resumen del objeto que contamina el estado.
ASUNTOS_EXCLUIDOS: tuple[str, ...] = ("OBLIGACIONES NEGOCIABLES",)

# PROVISORIO: una rectificación o un complemento se extrae con el tipo `modificacion` (el traductor lee actos, no `Rectificacion[T]`).
# La consolidación de rectificaciones como tales (aplicarlas al aviso que corrigen) está pendiente: docs/empresas.md, 17.4 y 17.5.
RECTIFICACIONES_COMO_MODIFICACION = True
