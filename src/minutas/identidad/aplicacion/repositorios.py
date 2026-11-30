"""Puertos de persistencia del contexto Identidad.

Los repositorios buscan y guardan; qué significa no encontrar algo lo deciden los casos de uso.
"""

from datetime import datetime
from typing import Protocol

from minutas.identidad.dominio.email import Email
from minutas.identidad.dominio.identidad_verificada import IdentidadVerificada
from minutas.identidad.dominio.membresia import Membresia
from minutas.identidad.dominio.sesion import PoliticaDeSesiones, Sesion
from minutas.identidad.dominio.usuario import Usuario
from minutas.identidad.dominio.usuario_id import UsuarioId


class RepositorioDeUsuarios(Protocol):
    async def obtener_por_identidad(self, identidad: IdentidadVerificada) -> Usuario | None:
        """El usuario con ese `sub`; si no hay, el pendiente con ese email."""
        ...

    async def obtener_por_id(self, usuario_id: UsuarioId) -> Usuario | None: ...

    async def listar_por_email(self, email: Email) -> list[Usuario]:
        """Pendientes y vinculados: entre vinculados el email puede repetirse."""
        ...

    async def agregar(self, usuario: Usuario) -> None:
        """Lanza `AdminYaInvitado` si ya hay un usuario pendiente con ese email."""
        ...

    async def guardar(self, usuario: Usuario) -> None: ...


class RepositorioDeSesiones(Protocol):
    async def agregar(self, sesion: Sesion) -> None: ...

    async def buscar_por_hash(self, hash_del_token: str) -> Sesion | None: ...

    async def guardar_uso(self, sesion: Sesion) -> bool:
        """Escribe el último uso solo si pasó una hora desde el guardado: de dos solicitudes
        a la vez, escribe una. Devuelve si escribió.

        `Sesion.registrar_uso` ya evita la escritura casi siempre; esta condición es la garantía.
        """
        ...

    async def eliminar_por_hash(self, hash_del_token: str) -> None: ...

    async def eliminar_de_usuario(self, usuario_id: UsuarioId) -> int: ...

    async def eliminar_vencidas(self, ahora: datetime, politica: PoliticaDeSesiones) -> int: ...


class LectorDeMembresias(Protocol):
    """Lo único que la unidad de plataforma puede hacer con las membresías (RLS): leerlas."""

    async def obtener_por_usuario(self, usuario_id: UsuarioId) -> Membresia | None: ...


class RepositorioDeMembresias(LectorDeMembresias, Protocol):
    async def agregar(self, membresia: Membresia) -> None: ...
