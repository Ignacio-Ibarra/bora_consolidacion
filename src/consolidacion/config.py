"""Configuración. La clave se lee del .env de la raíz del proyecto (nunca se escribe en otro lado)."""
import os
from pathlib import Path

from dotenv import load_dotenv

RAIZ = Path(__file__).resolve().parents[2]
load_dotenv(RAIZ / ".env")

DATA = RAIZ / "data"                      # cache de textos y estados (no se versiona)
BASE_URL = "https://generativelanguage.googleapis.com/v1beta/openai/"
MODELO = os.getenv("CONSOLIDACION_MODELO", "gemini-3.1-flash-lite")
TEMPERATURA = float(os.getenv("CONSOLIDACION_TEMPERATURA", "0.1"))
MAX_TOKENS = int(os.getenv("CONSOLIDACION_MAX_TOKENS", "12000"))
# Precios en US$ por token (entrada, salida). Agregá acá los modelos que pruebes para que el resumen calcule el costo;
# si un modelo no está, el costo queda en None (los tokens se informan igual).
PRECIOS = {
    "gemini-3.1-flash-lite": (0.25e-6, 1.50e-6),
    "gemini-3.1-pro-preview": (2.00e-6, 12.00e-6),
}

# Qué avisos entran al consolidador. El resto es "registro": se muestra pero no se baja el texto.
# Se compara con el rubro en mayúsculas y por prefijo. Editá estas listas para probar otras reglas.
RUBROS_ENTRADA = (
    "CONTRATO SRL", "CONSTITUCION SA", "CONSTITUCION",          # constitución
    "MODIFICACIONES SRL", "REFORMA SA", "AVISOS COMERCIALES",   # modificación
)
# Asuntos (del timeline, en mayúsculas) que mandan un aviso a "registro" aunque su rubro entre: no se baja su texto ni se
# consolida. Las obligaciones negociables son AVISOS COMERCIALES pero no cambian nada de la sociedad y transcriben un resumen
# del objeto que contamina el estado.
ASUNTOS_EXCLUIDOS: tuple[str, ...] = ("OBLIGACIONES NEGOCIABLES",)


def api_key() -> str:
    clave = os.getenv("GEMINI_API_KEY")
    if not clave:
        raise RuntimeError("Falta GEMINI_API_KEY: copiá .env.example a .env y completalo.")
    return clave
