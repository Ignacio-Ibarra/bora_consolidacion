"""Enfoque A: modelo de ACTOS de un aviso de modificación (lo que el LLM extrae de UN aviso, sin ver ningún estado).

Punto de partida: el esquema v8.2 del scratchpad, con los ajustes para la consolidación (se anotan al lado de cada campo).
Fuente de las reglas: `revisar_gold_tabla.xlsx`. No se guardan ni se parsean las reformas de artículos.
"""
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field


class Persona(BaseModel):
    model_config = ConfigDict(extra="ignore")
    name: str
    dni: Optional[int] = None
    cuit: Optional[int] = None
    personal_address: Optional[str] = Field(default=None, description="Domicilio real, si figura. No es el domicilio especial.")
    special_address: Optional[str] = Field(default=None, description="Domicilio especial constituido por la persona (directores, gerentes, administradores, síndicos), tal como figura en el texto, completo. Null si no lo dice. No es la sede social ni el domicilio real.")


class _Base(BaseModel):
    model_config = ConfigDict(extra="ignore")


class Designacion(_Base):
    """Alguien es designado o asume un cargo (presidente, director, gerente, administrador, síndico, apoderado)."""
    persona: Persona = Field(description="Persona designada, renovada o ratificada.")
    cargo: Optional[str] = Field(default=None, description="presidente, vicepresidente, director titular, director suplente, gerente, administrador, síndico, apoderado, etc.")
    caracter: Optional[Literal["titular", "suplente"]] = None


class Cese(_Base):
    """Alguien deja un cargo. Una renuncia seguida de una designación son DOS eventos (un Cese y una Designacion)."""
    persona: Persona = Field(description="Persona que deja el cargo.")
    cargo: Optional[str] = Field(default=None, description="Solo si el texto dice de qué cargo cesa ('renuncia como gerente'). Si dice solo 'cesa X' o 'renunció X', null: no lo deduzcas. El consolidador cierra entonces todos los cargos vigentes de esa persona.")
    caracter: Optional[Literal["titular", "suplente"]] = Field(default=None, description="Solo si el texto lo dice. Si no, null.")
    motivo: Optional[Literal["renuncia", "remocion", "vencimiento", "fallecimiento", "otro"]] = None


class ParteCesion(BaseModel):
    """Una persona que cede o que recibe cuotas o acciones."""
    model_config = ConfigDict(extra="ignore")
    persona: Persona
    cantidad: Optional[int] = Field(default=None, description="Cuotas o acciones que cede (si es cedente) o recibe (si es cesionario) ESTA persona, solo si el texto lo informa. Si no lo dice, null.")
    porcentaje: Optional[float] = None


class Cesion(_Base):
    """Una operación de cesión de cuotas o transferencia de acciones, tal como la describe el texto: quiénes ceden y quiénes reciben. NO armes pares cedente-cesionario ni repartas cantidades por tu cuenta: si el texto solo informa lo que cede cada cedente o lo que recibe cada cesionario, completá solo eso. Ejemplos: 'A cede 100 cuotas a B' = un cedente y un cesionario; 'A cedió a B (20) y a C (30)' = un cedente y dos cesionarios con su cantidad; 'A y B ceden 1000 cuotas a C y D' = dos cedentes y dos cesionarios sin cantidades por persona y cantidad_total 1000; 'ceden A 80, B 64, adquiriendo C 144' = tres partes con su cantidad. Dos operaciones distintas del texto son dos Cesion."""
    cedentes: list[ParteCesion] = Field(default_factory=list, description="Quienes ceden.")
    cesionarios: list[ParteCesion] = Field(default_factory=list, description="Quienes reciben.")
    cantidad_total: Optional[int] = Field(default=None, description="Cuotas o acciones cedidas en total, si el texto informa el total.")
    forma: Optional[str] = Field(default=None, max_length=100, description="Solo si el texto dice expresamente que es gratuita, una donación u onerosa, o informa un precio. Si no lo dice, null.")


class Capital(_Base):
    """Aumento o reducción de capital."""
    capital_anterior: Optional[int] = Field(default=None, description="En pesos, sin puntos ni comas, solo si figura.")
    capital_nuevo: Optional[int] = Field(default=None, description="En pesos, sin puntos ni comas, solo si figura.")


class Sede(_Base):
    """Cambio de domicilio o sede social."""
    sede_nueva: str = Field(description="Dirección nueva tal como figura en el texto, completa (calle, número, piso, departamento u oficina, localidad). No la normalices ni la acortes.")
    sede_anterior: Optional[str] = Field(default=None, description="Tal como figura en el texto, completa. Solo si figura.")


class Objeto(_Base):
    """Cambio del objeto social."""
    objeto_nuevo: str = Field(description="El texto del objeto tal como lo transcribe el aviso. Si el aviso solo transcribe las actividades que se incorporan, es solo ese texto.")
    modo: Literal["reemplaza", "agrega"] = Field(default="reemplaza", description="'agrega' si el aviso AMPLÍA el objeto e incorpora actividades ('amplió su objeto', 'incorporó las siguientes actividades') y transcribe solo las nuevas; 'reemplaza' si transcribe el objeto completo nuevo.")


class Denominacion(_Base):
    """Cambio de razón social."""
    denominacion_anterior: Optional[str] = None
    denominacion_nueva: str


class Plazo(_Base):
    """Prórroga o reconducción de la duración de la sociedad."""
    anios: Optional[int] = Field(default=None, description="Duración total de la sociedad en años, solo si el texto la da en años ('noventa y nueve años' = 99). Null si es otra forma (hasta una fecha, desde la inscripción sin cifra).")
    plazo_nuevo: str = Field(description="Duración nueva, tal como figura en el texto.")


class CierreEjercicio(_Base):
    """Cambio de la fecha de cierre del ejercicio económico."""
    cierre: str = Field(description="Día y mes de cierre, formato DD/MM (por ejemplo 31/12 para 'el 31 de diciembre de cada año').")


class Sindicatura(_Base):
    """Cambia el régimen de fiscalización: se incorpora sindicatura o se prescinde de ella."""
    tiene_sindicatura: bool = Field(description="True si se incorpora o establece sindicatura. False solo si el texto dice expresamente que se prescinde de ella. Si el aviso solo designa o cesa síndicos, no es un cambio de régimen: no uses este campo.")


class Jurisdiccion(_Base):
    """La sociedad sale de la Ciudad de Buenos Aires (IGJ) o llega a ella."""
    destino_u_origen: str


class Transformacion(_Base):
    """Cambio de tipo societario (por ejemplo SRL a SA, SA a SAU)."""
    tipo_anterior: Optional[str] = None
    tipo_nuevo: str


class Subsanacion(_Base):
    """Regularización de la sociedad. Las personas con cargo se informan además en `designaciones`, y las demás reformas (plazo, capital, etc.) en sus campos."""
    detalle: Optional[str] = Field(default=None, max_length=200, description="UNA oración corta. Nunca repitas el texto del aviso.")


class Titular(BaseModel):
    """Un titular de cuotas o acciones, tal como lo declara el aviso."""
    model_config = ConfigDict(extra="ignore")
    persona: Persona
    cantidad: Optional[int] = Field(default=None, description="Cuotas o acciones que figuran para esta persona, solo si el texto las informa.")


class Acto(BaseModel):
    """Una resolución con su fecha: acta de reunión o asamblea, escritura o instrumento. Un aviso trae uno o varios actos (cada fecha distinta es un acto). Una escritura que protocoliza un acta ya fechada es la misma resolución, no otro acto: usá la fecha del acta. Lo que se resolvió en el acto va en los campos de abajo; los que no se resolvieron quedan en null."""
    model_config = ConfigDict(extra="ignore")
    fecha: Optional[str] = Field(default=None, description="Fecha del acta, escritura o instrumento (no la de publicación), YYYY-MM-DD.")
    organo: Optional[str] = Field(default=None, description="Quién resolvió: reunión de socios, asamblea ordinaria o extraordinaria, directorio, escritura, etc.")
    directorio_completo: Optional[bool] = Field(default=None, description="True solo si el acto designa el DIRECTORIO completo de una sociedad anónima (el texto dice 'designación de directorio', 'se designa el directorio', 'para integrar el directorio', un nuevo período): los cargos de directorio que no se nombran dejan de existir. False o null si solo se designan o reemplazan algunas personas.")
    composicion_declarada: Optional[list[Titular]] = Field(default=None, description="Solo si el texto DECLARA expresamente quiénes son los titulares del capital tras este acto ('el capital queda suscripto así', 'suscripto por X e Y en partes iguales', 'la tenencia accionaria queda: ...'). Transcribí a todos los titulares que nombra, con su cantidad si la dice ('en partes iguales' sin cifras: null). Nunca la deduzcas de cesiones, ni de la constitución, ni de aumentos de capital: si el texto no la declara, null.")
    designaciones: Optional[list[Designacion]] = Field(default=None, description="Una por cada persona designada, renovada o ratificada en su cargo en este acto. Null si el acto no designa a nadie.")
    ceses: Optional[list[Cese]] = Field(default=None, description="Uno por cada persona que deja un cargo en este acto. Null si nadie cesa.")
    cesiones: Optional[list[Cesion]] = Field(default=None, description="Una por cada operación de cesión de este acto. Null si no hay cesiones.")
    capital: Optional[Capital] = Field(default=None, description="Aumento o reducción de capital de este acto. Null si no cambia el capital.")
    sede: Optional[Sede] = Field(default=None, description="Cambio de sede social de este acto. Null si no cambia la sede.")
    objeto: Optional[Objeto] = None
    denominacion_cambio: Optional[Denominacion] = None
    plazo: Optional[Plazo] = None
    cierre_ejercicio: Optional[CierreEjercicio] = None
    sindicatura: Optional[Sindicatura] = None
    jurisdiccion: Optional[Jurisdiccion] = None
    transformacion: Optional[Transformacion] = None
    subsanacion: Optional[Subsanacion] = None


class Modificacion(BaseModel):
    """Un aviso de modificación: uno o varios actos, en orden cronológico."""
    model_config = ConfigDict(extra="ignore")
    nro_aviso_interno: Optional[str] = Field(default=None, description="Número propio del aviso: el del pie 'e. 04/05/2026 N° 28531/26 v. ...'. Formato 'NNNNN/AA', copiado como figura. Si hay más de un pie, el último. Null si no hay.")
    cuit_sociedad: Optional[int] = None
    actos: list[Acto] = Field(default_factory=list, description="Un acto por cada resolución con su fecha, en orden cronológico. Si el texto no distingue actos, uno solo.")

