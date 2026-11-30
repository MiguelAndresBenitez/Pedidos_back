"""Membresía: qué usuario administra qué local y con qué rol."""

from dataclasses import dataclass
from enum import StrEnum

from minutas.compartido.dominio.local_id import LocalId
from minutas.identidad.dominio.errores import UsuarioNoHabilitado
from minutas.identidad.dominio.usuario_id import UsuarioId


class Rol(StrEnum):
    ADMIN = "admin"

    def asegurar_puede_administrar(self) -> None:
        """Locales no conoce roles: Identidad decide quién entra al panel."""
        if self not in ROLES_QUE_ADMINISTRAN:
            raise UsuarioNoHabilitado()


ROLES_QUE_ADMINISTRAN = frozenset({Rol.ADMIN})


@dataclass(frozen=True, slots=True)
class Membresia:
    usuario_id: UsuarioId
    local_id: LocalId
    rol: Rol = Rol.ADMIN


def habilitar(membresia: Membresia | None) -> Membresia:
    """La única regla de quién entra al panel: tener una membresía con un rol que administre.

    La usan el login y cada solicitud del panel; si se suma un rol o una baja, cambia acá.
    """
    if membresia is None:
        raise UsuarioNoHabilitado()
    membresia.rol.asegurar_puede_administrar()
    return membresia
