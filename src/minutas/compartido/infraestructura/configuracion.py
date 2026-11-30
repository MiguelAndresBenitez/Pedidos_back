"""Configuración leída de variables de entorno MINUTAS_*, una clase por proceso."""

import re
from datetime import timedelta
from pathlib import Path
from typing import Annotated, Literal, Self

from pydantic import SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

NivelDeRegistro = Literal["DEBUG", "INFO", "WARNING", "ERROR"]
Entorno = Literal["desarrollo", "pruebas", "produccion"]
# Un origen es esquema, host y puerto opcional, como lo manda el navegador: sin ruta ni barra.
PATRON_DE_ORIGEN = re.compile(r"https?://[a-z0-9.-]+(:[0-9]+)?")
# El navegador omite el puerto por defecto en `Origin`: un origen que lo escribe nunca coincide.
PATRON_DE_PUERTO_POR_DEFECTO = re.compile(r"https://[^:]+:443|http://[^:]+:80")


class Configuracion(BaseSettings):
    """Configuración de la API y la consola. Solo conoce la credencial del rol minutas_app."""

    model_config = SettingsConfigDict(env_prefix="MINUTAS_", frozen=True, extra="ignore")

    url_base_de_datos: SecretStr
    nivel_de_registro: NivelDeRegistro = "INFO"
    entorno: Entorno = "desarrollo"
    directorio_de_imagenes: Path = Path("/var/lib/minutas/imagenes")
    # Dónde se publican las imágenes; en producción, la URL completa (`https://morfeed.app/...`).
    url_de_imagenes: str = "/api/v1/imagenes"
    google_client_id: str
    origenes_permitidos: Annotated[frozenset[str], NoDecode]
    sesion_inactividad_maxima: timedelta = timedelta(days=7)
    sesion_duracion_maxima: timedelta = timedelta(days=30)

    @field_validator("origenes_permitidos", mode="before")
    @classmethod
    def separar_origenes(cls, valor: object) -> object:
        """`https://morfeed.app,http://localhost:5173` llega como un texto separado por comas."""
        if isinstance(valor, str):
            return frozenset(origen.strip() for origen in valor.split(",") if origen.strip())
        return valor

    @field_validator("origenes_permitidos")
    @classmethod
    def validar_origenes(cls, origenes: frozenset[str]) -> frozenset[str]:
        """Un origen mal escrito haría responder 403 a toda escritura: mejor no arrancar."""
        invalidos = sorted(
            origen
            for origen in origenes
            if not PATRON_DE_ORIGEN.fullmatch(origen)
            or PATRON_DE_PUERTO_POR_DEFECTO.fullmatch(origen)
        )
        if invalidos or not origenes:
            raise ValueError(
                f"orígenes inválidos: {invalidos or 'ninguno'} "
                "(sin barra final ni ruta, y sin el puerto por defecto :443 / :80)"
            )
        return origenes

    @model_validator(mode="after")
    def validar_sesion(self) -> Self:
        if not timedelta(0) < self.sesion_inactividad_maxima <= self.sesion_duracion_maxima:
            raise ValueError("la inactividad máxima tiene que ser positiva y no pasar la duración")
        return self

    @model_validator(mode="after")
    def validar_url_de_imagenes(self) -> Self:
        """En producción la API devuelve la URL completa de las imágenes, nunca una ruta."""
        if self.entorno == "produccion" and not self.url_de_imagenes.startswith("https://"):
            raise ValueError("en producción url_de_imagenes tiene que ser una URL https completa")
        return self


class ConfiguracionDeMigraciones(BaseSettings):
    """Configuración de Alembic. Solo conoce la credencial del rol minutas_owner."""

    model_config = SettingsConfigDict(env_prefix="MINUTAS_", frozen=True, extra="ignore")

    url_base_de_datos_migraciones: SecretStr
