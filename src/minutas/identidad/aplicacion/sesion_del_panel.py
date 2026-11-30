"""Lo que la API sabe de quien hizo la solicitud, y lo que entrega el login."""

from dataclasses import dataclass
from datetime import datetime

from minutas.compartido.dominio.local_id import LocalId
from minutas.identidad.dominio.email import Email
from minutas.identidad.dominio.membresia import Membresia, Rol
from minutas.identidad.dominio.token import Token
from minutas.identidad.dominio.usuario import Usuario
from minutas.identidad.dominio.usuario_id import UsuarioId


@dataclass(frozen=True, slots=True, kw_only=True)
class SesionDelPanel:
    usuario_id: UsuarioId
    email: Email
    local_id: LocalId
    rol: Rol

    @classmethod
    def de(cls, usuario: Usuario, membresia: Membresia) -> "SesionDelPanel":
        return cls(
            usuario_id=usuario.id,
            email=usuario.email,
            local_id=membresia.local_id,
            rol=membresia.rol,
        )


@dataclass(frozen=True, slots=True, kw_only=True)
class InicioDeSesion:
    """La sesión recién creada y su token, que no vuelve a estar disponible."""

    sesion: SesionDelPanel
    token: Token
    expira_en: datetime
