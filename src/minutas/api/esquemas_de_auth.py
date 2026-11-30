"""Esquemas HTTP de la autenticación."""

from pydantic import BaseModel, Field

from minutas.identidad.aplicacion.sesion_del_panel import SesionDelPanel
from minutas.identidad.dominio.membresia import Rol


class NonceHttp(BaseModel):
    nonce: str


class CredencialHttp(BaseModel):
    # Un ID token de Google ronda los 1.500 caracteres.
    credencial: str = Field(max_length=8192)


class UsuarioDeLaSesionHttp(BaseModel):
    """Identidad no conoce Locales: el panel pide el local aparte (`GET /panel/local`)."""

    usuario_id: str
    email: str
    rol: Rol

    @classmethod
    def desde_sesion(cls, sesion: SesionDelPanel) -> "UsuarioDeLaSesionHttp":
        return cls(usuario_id=str(sesion.usuario_id), email=sesion.email.valor, rol=sesion.rol)
