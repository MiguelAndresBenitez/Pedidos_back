"""Dobles en memoria del contexto Identidad: transacción que aplica al confirmar."""

from collections.abc import Callable
from copy import deepcopy
from dataclasses import dataclass, field
from datetime import datetime
from types import TracebackType
from typing import Self

from minutas.compartido.dominio.local_id import LocalId
from minutas.identidad.dominio.email import Email
from minutas.identidad.dominio.errores import (
    AdminYaInvitado,
    ServicioDeGoogleNoDisponible,
    TokenInvalido,
)
from minutas.identidad.dominio.identidad_verificada import IdentidadVerificada
from minutas.identidad.dominio.membresia import Membresia
from minutas.identidad.dominio.sesion import (
    INTERVALO_DE_REGISTRO_DE_USO,
    PoliticaDeSesiones,
    Sesion,
    SesionId,
)
from minutas.identidad.dominio.token import Token
from minutas.identidad.dominio.usuario import Usuario, UsuarioSinVincular, UsuarioVinculado
from minutas.identidad.dominio.usuario_id import UsuarioId


@dataclass
class EstadoDeIdentidad:
    usuarios: dict[UsuarioId, Usuario] = field(default_factory=dict)
    sesiones: dict[SesionId, Sesion] = field(default_factory=dict)
    membresias: dict[UsuarioId, Membresia] = field(default_factory=dict)


class BaseDeIdentidadEnMemoria:
    def __init__(self) -> None:
        self.estado = EstadoDeIdentidad()

    def crear_unidad(self) -> "UnidadDeIdentidadEnMemoria":
        return UnidadDeIdentidadEnMemoria(self)

    def crear_unidad_del_alta(self, local_id: LocalId) -> "UnidadDelAltaDeAdminEnMemoria":
        return UnidadDelAltaDeAdminEnMemoria(self, local_id)


class UsuariosEnMemoria:
    def __init__(self, estado: EstadoDeIdentidad) -> None:
        self._estado = estado

    async def obtener_por_identidad(self, identidad: IdentidadVerificada) -> Usuario | None:
        usuarios = list(self._estado.usuarios.values())
        por_sub: list[Usuario] = [
            u for u in usuarios if isinstance(u, UsuarioVinculado) and u.sub == identidad.sub
        ]
        pendientes: list[Usuario] = [
            u for u in usuarios if isinstance(u, UsuarioSinVincular) and u.email == identidad.email
        ]
        return next(iter(por_sub + pendientes), None)

    async def obtener_por_id(self, usuario_id: UsuarioId) -> Usuario | None:
        return self._estado.usuarios.get(usuario_id)

    async def listar_por_email(self, email: Email) -> list[Usuario]:
        return [u for u in self._estado.usuarios.values() if u.email == email]

    async def agregar(self, usuario: Usuario) -> None:
        """Como `uq_usuarios_email_pendiente`: un solo pendiente por email."""
        if any(
            isinstance(u, UsuarioSinVincular) and u.email == usuario.email
            for u in self._estado.usuarios.values()
        ):
            raise AdminYaInvitado("Ese email ya tiene una invitación pendiente")
        self._estado.usuarios[usuario.id] = usuario

    async def guardar(self, usuario: Usuario) -> None:
        self._estado.usuarios[usuario.id] = usuario


class SesionesEnMemoria:
    def __init__(self, estado: EstadoDeIdentidad) -> None:
        self._estado = estado

    async def agregar(self, sesion: Sesion) -> None:
        self._estado.sesiones[sesion.id] = sesion

    async def buscar_por_hash(self, hash_del_token: str) -> Sesion | None:
        return next(
            (s for s in self._estado.sesiones.values() if s.hash_del_token == hash_del_token), None
        )

    async def guardar_uso(self, sesion: Sesion) -> bool:
        guardada = self._estado.sesiones[sesion.id]
        escribe = guardada.ultimo_uso_en <= sesion.ultimo_uso_en - INTERVALO_DE_REGISTRO_DE_USO
        if escribe:
            self._estado.sesiones[sesion.id] = sesion
        return escribe

    async def eliminar_por_hash(self, hash_del_token: str) -> None:
        self._quedarse_con(lambda s: s.hash_del_token != hash_del_token)

    async def eliminar_de_usuario(self, usuario_id: UsuarioId) -> int:
        return self._quedarse_con(lambda s: s.usuario_id != usuario_id)

    async def eliminar_vencidas(self, ahora: datetime, politica: PoliticaDeSesiones) -> int:
        return self._quedarse_con(lambda s: s.esta_vigente(ahora, politica))

    def _quedarse_con(self, condicion: Callable[[Sesion], bool]) -> int:
        antes = len(self._estado.sesiones)
        self._estado.sesiones = {i: s for i, s in self._estado.sesiones.items() if condicion(s)}
        return antes - len(self._estado.sesiones)


class MembresiasEnMemoria:
    def __init__(self, estado: EstadoDeIdentidad, local_id: LocalId | None = None) -> None:
        self._estado = estado
        self._local_id = local_id

    async def obtener_por_usuario(self, usuario_id: UsuarioId) -> Membresia | None:
        return self._estado.membresias.get(usuario_id)

    async def agregar(self, membresia: Membresia) -> None:
        assert membresia.local_id == self._local_id, "RLS: solo se escribe el local fijado"
        self._estado.membresias[membresia.usuario_id] = membresia


class _TransaccionEnMemoria:
    """Trabaja sobre una copia del estado y la aplica al confirmar."""

    def __init__(self, base: BaseDeIdentidadEnMemoria) -> None:
        self._base = base
        self._copia = deepcopy(base.estado)

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(
        self,
        tipo: type[BaseException] | None,
        error: BaseException | None,
        traza: TracebackType | None,
    ) -> None:
        return None

    async def confirmar(self) -> None:
        self._base.estado = deepcopy(self._copia)


class UnidadDeIdentidadEnMemoria(_TransaccionEnMemoria):
    def __init__(self, base: BaseDeIdentidadEnMemoria) -> None:
        super().__init__(base)
        self.usuarios = UsuariosEnMemoria(self._copia)
        self.sesiones = SesionesEnMemoria(self._copia)
        self.membresias = MembresiasEnMemoria(self._copia)


class UnidadDelAltaDeAdminEnMemoria(_TransaccionEnMemoria):
    def __init__(self, base: BaseDeIdentidadEnMemoria, local_id: LocalId) -> None:
        super().__init__(base)
        self.local_id = local_id
        self.usuarios = UsuariosEnMemoria(self._copia)
        self.membresias = MembresiasEnMemoria(self._copia, local_id)


class VerificadorFalso:
    """Reconoce las credenciales que registró el test y guarda el último nonce que recibió."""

    def __init__(self) -> None:
        self.identidades: dict[str, IdentidadVerificada] = {}
        self.ultimo_nonce: str | None = None
        self.google_caido = False

    def registrar(self, credencial: str, sub: str, email: str) -> None:
        self.identidades[credencial] = IdentidadVerificada(sub, Email(email))

    async def verificar(self, credencial: str, nonce_esperado: str) -> IdentidadVerificada:
        self.ultimo_nonce = nonce_esperado
        if self.google_caido:
            raise ServicioDeGoogleNoDisponible("Google no responde")
        identidad = self.identidades.get(credencial)
        if identidad is None:
            raise TokenInvalido("La credencial de Google no es válida")
        return identidad


class GeneradorDeTokensFijo:
    """Tokens previsibles: `token-1`, `token-2`, ..."""

    def __init__(self) -> None:
        self._contador = 0

    def generar(self) -> Token:
        self._contador += 1
        return Token(f"token-{self._contador}")
