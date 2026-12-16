"""Modelo de la empresa consolidada: lo que devuelve el LLM en cada paso.

Editá este archivo para probar cambios del modelo. Las descripciones de los campos (`Field(description=...)`)
y los docstrings de las clases LLEGAN al LLM dentro del esquema JSON: son parte del prompt.
"""
from typing import Literal, Optional
from pydantic import BaseModel, ConfigDict, Field

class _B(BaseModel):
    model_config = ConfigDict(extra="ignore")

class Fuente(_B):
    """De qué aviso sale un dato y de qué acto."""
    aviso: str = Field(description="Id del aviso (por ejemplo A533388) que estableció o cambió por última vez este dato.")
    fecha_acto: Optional[str] = Field(default=None, description="Fecha de la resolución, escritura o instrumento que lo estableció, YYYY-MM-DD.")

class Persona(_B):
    """Una persona, definida UNA sola vez en `personas` con todos sus datos. Conservá todos los datos que algún aviso informe, aunque no cambien."""
    id: str = Field(description="Identificador corto y único de la persona, por ejemplo p1, p2, p3. Titulares, cargos y domicilios la referencian con este id.")
    name: str
    dni: Optional[int] = Field(default=None, description="Solo si figura completo en el texto. No completes ni corrijas números incompletos.")
    cuit: Optional[int] = None
    nacionalidad: Optional[str] = None
    estado_civil: Optional[str] = None
    profesion: Optional[str] = None
    fecha_nacimiento: Optional[str] = Field(default=None, description="YYYY-MM-DD.")
    domicilio_real: Optional[str] = Field(default=None, description="Domicilio personal, completo.")

class DomicilioEspecial(_B):
    """Domicilio constituido para notificaciones. No es la sede social ni el domicilio real; puede coincidir en dirección con ellos."""
    direccion: str = Field(description="Dirección completa.")
    persona_id: Optional[str] = Field(default=None, description="Id de la persona de `personas` a quien pertenece. Null si es de la sociedad o no se sabe.")
    fuente: Fuente

class Titular(_B):
    """Socio o accionista vigente. Un socio o suscriptor que un aviso nombra sin decir cuántas cuotas o acciones tiene es igualmente titular: cargalo con `cantidad` null."""
    persona_id: str = Field(description="Id de la persona en `personas`.")
    cantidad: Optional[int] = Field(default=None, description="Cuotas o acciones que tiene hoy. Null si ningún aviso lo informa; no lo deduzcas repartiendo el capital en partes iguales.")
    porcentaje: Optional[float] = None
    clase: Optional[str] = None
    fuente: Fuente

class Cargo(_B):
    """Persona que administra o fiscaliza hoy."""
    persona_id: str = Field(description="Id de la persona en `personas`.")
    cargo: str = Field(description="gerente, presidente, director, síndico, apoderado, etc.")
    caracter: Optional[Literal["titular", "suplente"]] = None
    domicilio_especial: Optional[DomicilioEspecial] = None
    fuente: Fuente

class Capital(_B):
    monto: Optional[int] = Field(default=None, description="En pesos, sin puntos ni comas.")
    cantidad_cuotas_o_acciones: Optional[int] = None
    valor_nominal: Optional[int] = None
    integracion_porcentaje: Optional[int] = None
    integracion_plazo: Optional[str] = None
    fuente: Fuente

class Sede(_B):
    direccion: str = Field(description="Dirección completa de la sede social vigente.")
    fuente: Fuente

class Objeto(_B):
    texto: str = Field(description="Objeto social vigente, completo. Solo cambia con una reforma del estatuto o contrato, o con la constitución: los resúmenes del objeto que aparecen en avisos de obligaciones negociables u otros avisos que no reforman nada NO lo modifican. Si una reforma amplía el objeto transcribiendo solo las actividades nuevas, agregalas al final del objeto vigente.")
    fuente: Fuente

class Plazo(_B):
    anios: Optional[int] = None
    vence: Optional[str] = Field(default=None, description="Fecha de vencimiento si figura, YYYY-MM-DD.")
    fuente: Fuente

class Sindicatura(_B):
    prescinde: Optional[bool] = Field(default=None, description="True si el texto dice que se prescinde de sindicatura; False si un aviso dice que se incorpora o designa sindicatura; null si no se sabe.")
    sindicos: list[Cargo] = Field(default_factory=list)

class AvisoAplicado(_B):
    aviso: str
    rubro: str
    fecha_publicacion: str = Field(description="YYYY-MM-DD.")
    actos: list[str] = Field(default_factory=list, description="Resumen corto de lo que resolvió cada acto de ese aviso.")

class EmpresaConsolidada(_B):
    """Estado vigente de una sociedad después de aplicar, en orden, todos los avisos."""
    tipo_societario: Optional[str] = None
    personas: list[Persona] = Field(default_factory=list, description="Todas las personas físicas o jurídicas que aparecen en los avisos (socios, gerentes, cedentes, cesionarios), cada una UNA vez y con todos sus datos.")
    fecha_constitucion: Optional[str] = Field(default=None, description="De la constitución original, YYYY-MM-DD.")
    sede: Optional[Sede] = None
    objeto: Optional[Objeto] = None
    plazo: Optional[Plazo] = None
    cierre_ejercicio: Optional[str] = Field(default=None, description="Formato DD/MM, por ejemplo 31/10.")
    capital: Optional[Capital] = None
    titulares: list[Titular] = Field(default_factory=list, description="Listado de titulares o socios dueños de la sociedad")
    administradores: list[Cargo] = Field(default_factory=list, description="Listado de gerentes, directivos o administradores que administran la sociedad")
    sindicatura: Optional[Sindicatura] = None
    avisos_aplicados: list[AvisoAplicado] = Field(default_factory=list, description="En orden cronológico.")
    advertencias: list[str] = Field(default_factory=list, description="Datos incompletos, raros o contradictorios que se encontraron. No los corrijas: anotalos.")
