"""Modelos de estado basados en los de bora_parser (`ParsedDataContratoSRL`, `ParsedDataConstSA`).

Mismos nombres de campos que bora_parser, con estos cambios:
- `fecha_acto` en lo que cambia con los avisos (socios, gerentes/directores, capital) y `fechas_acto` para los datos sueltos de la
  sociedad: es la fecha del acto (escritura, acta, reunión o instrumento) que fijó el valor VIGENTE. No es la fecha de publicación.
- `special_address` (domicilio especial) en gerentes y directores.
- `advertencias`: dudas y contradicciones.
- Sin `nro_aviso_interno`, sin `avisos_aplicados` y sin `fuente`: eso lo sabe el programa.
`incorporation_date` sigue siendo la fecha del contrato o escritura de constitución y no cambia nunca.
Las descripciones de los campos llegan al LLM: son parte del prompt.
"""
from typing import Annotated, Literal, Optional, Union

from pydantic import BaseModel, ConfigDict, Field


class _B(BaseModel):
    model_config = ConfigDict(extra="ignore")


_FECHA = "Fecha (YYYY-MM-DD) del acto (escritura, acta, reunión o instrumento) que estableció o confirmó por última vez este dato. No es la fecha de publicación. Null si el texto no la dice."


class FechasActo(_B):
    """Fecha del acto que fijó el valor vigente de cada dato suelto de la sociedad."""
    company_address: Optional[str] = Field(default=None, description=_FECHA)
    corporate_purpose: Optional[str] = Field(default=None, description=_FECHA)
    duration_years: Optional[str] = Field(default=None, description=_FECHA)
    fiscal_year_close: Optional[str] = Field(default=None, description=_FECHA)
    has_sindicatura: Optional[str] = Field(default=None, description=_FECHA)


# ---------------------------------------------------------------- SRL
class SRLPartner(_B):
    """Socio vigente. Un socio que cedió todas sus cuotas ya no está."""
    name: str
    dni: Optional[int] = None
    cuit: Optional[int] = None
    personal_address: Optional[str] = None
    nationality: Optional[str] = None
    civil_status: Optional[str] = None
    profession: Optional[str] = None
    birth_date: Optional[str] = None
    cuotas: Optional[int] = Field(default=None, description="Cuotas que tiene hoy. Null si ningún aviso lo permite calcular.")
    fecha_acto: Optional[str] = Field(default=None, description=_FECHA)


class GerenteEntry(_B):
    """Gerente vigente. Quien renunció o fue removido ya no está."""
    name: str
    role: Optional[str] = Field(default=None, description='"titular" o "suplente"')
    dni: Optional[int] = None
    cuit: Optional[int] = None
    personal_address: Optional[str] = None
    special_address: Optional[str] = Field(default=None, description="Domicilio especial constituido para notificaciones. No es la sede ni el domicilio real.")
    fecha_acto: Optional[str] = Field(default=None, description=_FECHA)


class CapitalSRL(_B):
    total_amount: Optional[int] = None
    total_cuotas: Optional[int] = None
    cuota_nominal_value: Optional[int] = None
    integration_percentage: Optional[int] = None
    integration_term: Optional[str] = None
    fecha_acto: Optional[str] = Field(default=None, description=_FECHA)


class EstadoSRL(_B):
    """Estado vigente de una SRL."""
    incorporation_date: Optional[str] = Field(default=None, description="Fecha del contrato o escritura de constitución, YYYY-MM-DD. No cambia.")
    partners: list[SRLPartner] = Field(default_factory=list)
    gerentes: list[GerenteEntry] = Field(default_factory=list)
    capital: Optional[CapitalSRL] = None
    company_address: Optional[str] = Field(default=None, description="Sede social vigente, completa.")
    duration_years: Optional[int] = None
    fiscal_year_close: Optional[str] = Field(default=None, description="Formato DD/MM, por ejemplo 31/10.")
    has_sindicatura: Optional[bool] = Field(default=None, description="True solo si un aviso dice que hay sindicatura; False solo si dice expresamente que se prescinde de ella; null si ningún aviso lo dice. No lo infieras del silencio.")
    corporate_purpose: Optional[str] = Field(default=None, description="Objeto social vigente, completo.")
    fechas_acto: FechasActo = Field(default_factory=FechasActo)
    advertencias: list[str] = Field(default_factory=list, description="Contradicciones, datos inconsistentes o que no se pudieron determinar. No repitas reglas ni datos faltantes sin importancia.")


# ---------------------------------------------------------------- SA
class IndividualPartner(_B):
    """Socio o accionista que es una persona física."""
    type: Literal["individual"] = Field(description='Siempre exactamente "individual" (persona física).')
    name: str
    dni: Optional[int] = None
    cuit: Optional[int] = None
    personal_address: Optional[str] = None
    nationality: Optional[str] = None
    civil_status: Optional[str] = None
    profession: Optional[str] = None
    birth_date: Optional[str] = None
    shares: Optional[int] = Field(default=None, description="Acciones que tiene hoy. Null si ningún aviso lo informa.")
    fecha_acto: Optional[str] = Field(default=None, description=_FECHA)


class CompanyPartner(_B):
    """Socio o accionista que es una persona jurídica (una sociedad)."""
    type: Literal["company"] = Field(description='Siempre exactamente "company" (persona jurídica).')
    name: str
    cuit: Optional[int] = None
    legal_address: Optional[str] = None
    shares: Optional[int] = Field(default=None, description="Acciones que tiene hoy. Null si ningún aviso lo informa.")
    fecha_acto: Optional[str] = Field(default=None, description=_FECHA)


Partner = Annotated[Union[IndividualPartner, CompanyPartner], Field(discriminator="type")]


class DirectorEntry(_B):
    """Miembro del directorio vigente. Quien renunció ya no está."""
    name: str
    role: Optional[str] = Field(default=None, description="Presidente, vicepresidente, director titular, director suplente, etc.")
    dni: Optional[int] = None
    cuit: Optional[int] = None
    personal_address: Optional[str] = None
    special_address: Optional[str] = Field(default=None, description="Domicilio especial constituido para notificaciones. No es la sede ni el domicilio real.")
    fecha_acto: Optional[str] = Field(default=None, description=_FECHA)


class CapitalSA(_B):
    total_amount: Optional[int] = None
    total_shares: Optional[int] = None
    share_nominal_value: Optional[int] = None
    fecha_acto: Optional[str] = Field(default=None, description=_FECHA)


class EstadoSA(_B):
    """Estado vigente de una SA."""
    incorporation_date: Optional[str] = Field(default=None, description="Fecha del contrato o escritura de constitución, YYYY-MM-DD. No cambia.")
    partners: list[Partner] = Field(default_factory=list, description="Socios o accionistas conocidos. Los fundadores siguen siendo socios aunque ningún aviso diga cuántas acciones tienen.")
    directors: list[DirectorEntry] = Field(default_factory=list)
    capital: Optional[CapitalSA] = None
    company_address: Optional[str] = Field(default=None, description="Sede social vigente, completa.")
    duration_years: Optional[int] = None
    fiscal_year_close: Optional[str] = Field(default=None, description="Formato DD/MM, por ejemplo 31/10.")
    has_sindicatura: Optional[bool] = Field(default=None, description="True solo si un aviso dice que hay sindicatura; False solo si dice expresamente que se prescinde de ella; null si ningún aviso lo dice. No lo infieras del silencio.")
    corporate_purpose: Optional[str] = Field(default=None, description="Objeto social vigente, completo.")
    fechas_acto: FechasActo = Field(default_factory=FechasActo)
    advertencias: list[str] = Field(default_factory=list, description="Contradicciones, datos inconsistentes o que no se pudieron determinar. No repitas reglas ni datos faltantes sin importancia.")


ESTADOS = {"SRL": EstadoSRL, "SA": EstadoSA}
RUBROS_CONSTITUCION = {"CONTRATO SRL": "SRL", "CONSTITUCION SA": "SA"}


def tipo_por_rubro(avisos: list[dict]) -> str:
    """SRL o SA según el rubro del primer aviso de constitución de la historia."""
    for a in avisos:
        t = RUBROS_CONSTITUCION.get(a["rubro"].upper())
        if t:
            return t
    raise LookupError("No hay un aviso de constitución (CONTRATO SRL / CONSTITUCION SA) para saber el tipo; pasá tipo= a mano.")
