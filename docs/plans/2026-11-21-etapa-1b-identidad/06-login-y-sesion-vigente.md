# Tarea 6: Puertos de Identidad, nonce, login, sesión vigente y logout

**Archivos:**
- Crear: `src/minutas/identidad/aplicacion/cerrar_sesion.py`
- Crear: `src/minutas/identidad/aplicacion/crear_nonce_de_login.py`
- Crear: `src/minutas/identidad/aplicacion/generador_de_tokens.py`
- Crear: `src/minutas/identidad/aplicacion/iniciar_sesion_con_google.py`
- Crear: `src/minutas/identidad/aplicacion/nonce_de_login.py`
- Crear: `src/minutas/identidad/aplicacion/obtener_sesion_vigente.py`
- Crear: `src/minutas/identidad/aplicacion/repositorios.py`
- Crear: `src/minutas/identidad/aplicacion/sesion_del_panel.py`
- Crear: `src/minutas/identidad/aplicacion/unidades_de_trabajo.py`
- Crear: `src/minutas/identidad/aplicacion/verificador_de_identidad.py`
- Crear: `tests/soporte/identidad_en_memoria.py`
- Test: `tests/unitarios/identidad/test_login_y_sesion.py`

---

## Decisiones de diseño

**Puertos:** `VerificadorDeIdentidad.verificar(credencial, nonce_esperado)`, `GeneradorDeTokens` (los tests inyectan uno fijo), repositorios de usuarios y sesiones, y dos unidades de trabajo: `UnidadDeIdentidad` (plataforma) y `UnidadDelAltaDeAdmin` (con el local fijado, tarea 7).
- Las membresías tienen dos puertos: `LectorDeMembresias`, lo único que expone la unidad de plataforma (el RLS no la deja escribir), y `RepositorioDeMembresias`, que suma `agregar` y solo tiene la unidad del alta.

**Los repositorios buscan, los casos de uso deciden:** `obtener_por_identidad` y `obtener_por_usuario` devuelven `None` si no hay; que eso sea `usuario_no_habilitado` lo dice `habilitar` (tarea 4).

**Casos de uso, uno por flujo (sin un servicio que haga todo):**
- `CrearNonceDeLogin`: un secreto para la cookie; su hash es el `nonce` (`NonceDeLogin`).
- `IniciarSesionConGoogle`: sin el secreto del nonce es `TokenInvalido`; verifica la credencial contra el hash del secreto, reconoce al usuario, lo habilita y crea la sesión. Si el navegador traía otra sesión (`token_anterior`), la cierra: rotación.
- `ObtenerSesionVigente`: sesión, membresía y rol en una sola transacción de plataforma; devuelve `SesionDelPanel(usuario_id, email, local_id, rol)`. Solo escribe (y confirma) si el último uso se movió, así que casi ninguna solicitud escribe. No borra la sesión vencida: la borra la purga.
- `CerrarSesion`: idempotente.

**Desvío del diseño:** `SesionDelPanel` suma el email, que necesita `GET /auth/me`. Cuesta leer `usuarios` en cada solicitud del panel.

**Dobles:** transacción que aplica al confirmar, el índice de email pendiente, RLS simulado en las membresías, un verificador falso que registra el último nonce y un generador de tokens fijo.

---

## Paso 1: Escribir el test que falla

`tests/soporte/identidad_en_memoria.py`:

```python
"""Dobles en memoria del contexto Identidad: transacción que aplica al confirmar."""

from collections.abc import Callable
from copy import deepcopy
from dataclasses import dataclass, field
from datetime import datetime
from types import TracebackType
from typing import Self

from minutas.compartido.dominio.local_id import LocalId
from minutas.identidad.dominio.email import Email
from minutas.identidad.dominio.errores import AdminYaInvitado, TokenInvalido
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

    def registrar(self, credencial: str, sub: str, email: str) -> None:
        self.identidades[credencial] = IdentidadVerificada(sub, Email(email))

    async def verificar(self, credencial: str, nonce_esperado: str) -> IdentidadVerificada:
        self.ultimo_nonce = nonce_esperado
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
```

`tests/unitarios/identidad/test_login_y_sesion.py`:

```python
from datetime import UTC, datetime, timedelta

import pytest

from minutas.compartido.dominio.local_id import LocalId
from minutas.identidad.aplicacion.cerrar_sesion import CerrarSesion
from minutas.identidad.aplicacion.crear_nonce_de_login import CrearNonceDeLogin
from minutas.identidad.aplicacion.iniciar_sesion_con_google import IniciarSesionConGoogle
from minutas.identidad.aplicacion.obtener_sesion_vigente import ObtenerSesionVigente
from minutas.identidad.dominio.email import Email
from minutas.identidad.dominio.errores import (
    SesionRequerida,
    TokenInvalido,
    UsuarioNoHabilitado,
)
from minutas.identidad.dominio.membresia import Membresia, Rol
from minutas.identidad.dominio.sesion import PoliticaDeSesiones
from minutas.identidad.dominio.token import Token
from minutas.identidad.dominio.usuario import UsuarioVinculado, invitar_usuario
from soporte.identidad_en_memoria import (
    BaseDeIdentidadEnMemoria,
    GeneradorDeTokensFijo,
    VerificadorFalso,
)

AHORA = datetime(2026, 11, 13, 12, 0, tzinfo=UTC)
POLITICA = PoliticaDeSesiones(
    inactividad_maxima=timedelta(days=7), duracion_maxima=timedelta(days=30)
)
LOCAL = LocalId.generar()
ANA = Email("ana@ejemplo.com")
SECRETO = Token("secreto-del-nonce")


@pytest.fixture
def base() -> BaseDeIdentidadEnMemoria:
    """Ana invitada como admin de un local, todavía sin entrar."""
    base = BaseDeIdentidadEnMemoria()
    ana = invitar_usuario(ANA)
    base.estado.usuarios[ana.id] = ana
    base.estado.membresias[ana.id] = Membresia(ana.id, LOCAL)
    return base


@pytest.fixture
def verificador() -> VerificadorFalso:
    verificador = VerificadorFalso()
    verificador.registrar("credencial-de-ana", "sub-ana", "ana@ejemplo.com")
    return verificador


def login(base: BaseDeIdentidadEnMemoria, verificador: VerificadorFalso) -> IniciarSesionConGoogle:
    return IniciarSesionConGoogle(verificador, GeneradorDeTokensFijo(), base.crear_unidad, POLITICA)


def test_crear_nonce_de_login_da_el_hash_del_secreto() -> None:
    nonce = CrearNonceDeLogin(GeneradorDeTokensFijo()).ejecutar()

    assert nonce.secreto == Token("token-1")
    assert nonce.nonce == Token("token-1").hash()


async def test_iniciar_sesion_vincula_y_crea_la_sesion(
    base: BaseDeIdentidadEnMemoria, verificador: VerificadorFalso
) -> None:
    inicio = await login(base, verificador).ejecutar("credencial-de-ana", SECRETO, AHORA)

    assert inicio.sesion.local_id == LOCAL
    assert inicio.sesion.rol == Rol.ADMIN
    assert inicio.token == Token("token-1")
    assert verificador.ultimo_nonce == SECRETO.hash()
    [usuario] = base.estado.usuarios.values()
    assert isinstance(usuario, UsuarioVinculado)
    assert usuario.sub == "sub-ana"
    [sesion] = base.estado.sesiones.values()
    assert sesion.hash_del_token == Token("token-1").hash()


async def test_iniciar_sesion_sin_el_secreto_del_nonce_es_token_invalido(
    base: BaseDeIdentidadEnMemoria, verificador: VerificadorFalso
) -> None:
    with pytest.raises(TokenInvalido):
        await login(base, verificador).ejecutar("credencial-de-ana", None, AHORA)
    assert verificador.ultimo_nonce is None


async def test_iniciar_sesion_sin_invitacion_no_esta_habilitado(
    base: BaseDeIdentidadEnMemoria, verificador: VerificadorFalso
) -> None:
    verificador.registrar("credencial-de-beto", "sub-beto", "beto@ejemplo.com")

    with pytest.raises(UsuarioNoHabilitado):
        await login(base, verificador).ejecutar("credencial-de-beto", SECRETO, AHORA)
    assert base.estado.sesiones == {}


async def test_iniciar_sesion_con_el_email_de_un_vinculado_ajeno_no_esta_habilitado(
    base: BaseDeIdentidadEnMemoria, verificador: VerificadorFalso
) -> None:
    await login(base, verificador).ejecutar("credencial-de-ana", SECRETO, AHORA)
    verificador.registrar("otra-cuenta", "sub-otro", "ana@ejemplo.com")

    with pytest.raises(UsuarioNoHabilitado):
        await login(base, verificador).ejecutar("otra-cuenta", SECRETO, AHORA)


async def test_obtener_sesion_vigente_devuelve_usuario_local_y_rol(
    base: BaseDeIdentidadEnMemoria, verificador: VerificadorFalso
) -> None:
    inicio = await login(base, verificador).ejecutar("credencial-de-ana", SECRETO, AHORA)
    luego = AHORA + timedelta(hours=2)

    sesion = await ObtenerSesionVigente(base.crear_unidad, POLITICA).ejecutar(inicio.token, luego)

    assert sesion == inicio.sesion
    [guardada] = base.estado.sesiones.values()
    assert guardada.ultimo_uso_en == luego


async def test_obtener_sesion_vigente_vencida_o_desconocida_falla(
    base: BaseDeIdentidadEnMemoria, verificador: VerificadorFalso
) -> None:
    inicio = await login(base, verificador).ejecutar("credencial-de-ana", SECRETO, AHORA)
    obtener = ObtenerSesionVigente(base.crear_unidad, POLITICA)

    with pytest.raises(SesionRequerida):
        await obtener.ejecutar(inicio.token, AHORA + timedelta(days=8))
    with pytest.raises(SesionRequerida):
        await obtener.ejecutar(Token("otro"), AHORA)


async def test_obtener_sesion_vigente_sin_membresia_no_esta_habilitado(
    base: BaseDeIdentidadEnMemoria, verificador: VerificadorFalso
) -> None:
    inicio = await login(base, verificador).ejecutar("credencial-de-ana", SECRETO, AHORA)
    base.estado.membresias.clear()

    with pytest.raises(UsuarioNoHabilitado):
        await ObtenerSesionVigente(base.crear_unidad, POLITICA).ejecutar(inicio.token, AHORA)


async def test_cerrar_sesion_borra_la_sesion_y_es_idempotente(
    base: BaseDeIdentidadEnMemoria, verificador: VerificadorFalso
) -> None:
    inicio = await login(base, verificador).ejecutar("credencial-de-ana", SECRETO, AHORA)

    await CerrarSesion(base.crear_unidad).ejecutar(inicio.token)
    await CerrarSesion(base.crear_unidad).ejecutar(inicio.token)

    assert base.estado.sesiones == {}


async def test_iniciar_sesion_cierra_la_sesion_anterior_del_navegador(
    base: BaseDeIdentidadEnMemoria, verificador: VerificadorFalso
) -> None:
    primera = await login(base, verificador).ejecutar("credencial-de-ana", SECRETO, AHORA)

    await login(base, verificador).ejecutar(
        "credencial-de-ana", SECRETO, AHORA, token_anterior=primera.token
    )

    assert len(base.estado.sesiones) == 1


async def test_obtener_sesion_vigente_antes_de_una_hora_no_escribe(
    base: BaseDeIdentidadEnMemoria, verificador: VerificadorFalso
) -> None:
    inicio = await login(base, verificador).ejecutar("credencial-de-ana", SECRETO, AHORA)
    antes = base.estado

    await ObtenerSesionVigente(base.crear_unidad, POLITICA).ejecutar(
        inicio.token, AHORA + timedelta(minutes=30)
    )

    assert base.estado is antes
```

## Paso 2: Correr el test y ver que falla

Run: `uv run pytest tests/unitarios/identidad/test_login_y_sesion.py -v`
Expected: FAIL con `ModuleNotFoundError: No module named 'minutas.identidad.aplicacion.cerrar_sesion'`

## Paso 3: Implementación

`src/minutas/identidad/aplicacion/cerrar_sesion.py`:

```python
"""Logout: borra la sesión del token. Sin sesión no pasa nada: es idempotente."""

from minutas.identidad.aplicacion.unidades_de_trabajo import FabricaDeUnidadesDeIdentidad
from minutas.identidad.dominio.token import Token


class CerrarSesion:
    def __init__(self, crear_unidad: FabricaDeUnidadesDeIdentidad) -> None:
        self._crear_unidad = crear_unidad

    async def ejecutar(self, token: Token) -> None:
        async with self._crear_unidad() as unidad:
            await unidad.sesiones.eliminar_por_hash(token.hash())
            await unidad.confirmar()
```

`src/minutas/identidad/aplicacion/crear_nonce_de_login.py`:

```python
"""Antes del botón de Google: un secreto para la cookie y su hash como `nonce`."""

from minutas.identidad.aplicacion.generador_de_tokens import GeneradorDeTokens
from minutas.identidad.aplicacion.nonce_de_login import NonceDeLogin


class CrearNonceDeLogin:
    def __init__(self, generador: GeneradorDeTokens) -> None:
        self._generador = generador

    def ejecutar(self) -> NonceDeLogin:
        return NonceDeLogin(self._generador.generar())
```

`src/minutas/identidad/aplicacion/generador_de_tokens.py`:

```python
"""Puerto que genera los secretos de las cookies; los tests inyectan uno fijo."""

from typing import Protocol

from minutas.identidad.dominio.token import Token


class GeneradorDeTokens(Protocol):
    def generar(self) -> Token: ...
```

`src/minutas/identidad/aplicacion/iniciar_sesion_con_google.py`:

```python
"""Login con Google: verifica la credencial atada al nonce y crea la sesión."""

from datetime import datetime

from minutas.identidad.aplicacion.generador_de_tokens import GeneradorDeTokens
from minutas.identidad.aplicacion.sesion_del_panel import InicioDeSesion, SesionDelPanel
from minutas.identidad.aplicacion.unidades_de_trabajo import FabricaDeUnidadesDeIdentidad
from minutas.identidad.aplicacion.verificador_de_identidad import VerificadorDeIdentidad
from minutas.identidad.dominio.errores import TokenInvalido, UsuarioNoHabilitado
from minutas.identidad.dominio.membresia import habilitar
from minutas.identidad.dominio.sesion import PoliticaDeSesiones, Sesion
from minutas.identidad.dominio.token import Token


class IniciarSesionConGoogle:
    def __init__(
        self,
        verificador: VerificadorDeIdentidad,
        generador: GeneradorDeTokens,
        crear_unidad: FabricaDeUnidadesDeIdentidad,
        politica: PoliticaDeSesiones,
    ) -> None:
        self._verificador = verificador
        self._generador = generador
        self._crear_unidad = crear_unidad
        self._politica = politica

    async def ejecutar(
        self,
        credencial: str,
        secreto_del_nonce: Token | None,
        ahora: datetime,
        ip: str | None = None,
        user_agent: str | None = None,
        token_anterior: Token | None = None,
    ) -> InicioDeSesion:
        """`token_anterior`: la sesión que el navegador traía, si traía; se cierra al rotar."""
        if secreto_del_nonce is None:
            raise TokenInvalido("Falta el nonce del login: volvé a intentar")
        identidad = await self._verificador.verificar(credencial, secreto_del_nonce.hash())
        async with self._crear_unidad() as unidad:
            encontrado = await unidad.usuarios.obtener_por_identidad(identidad)
            if encontrado is None:
                raise UsuarioNoHabilitado()
            usuario = encontrado.ingresar_con(identidad)
            membresia = habilitar(await unidad.membresias.obtener_por_usuario(usuario.id))
            if token_anterior is not None:
                await unidad.sesiones.eliminar_por_hash(token_anterior.hash())
            token = self._generador.generar()
            sesion = Sesion.iniciar(usuario.id, token, ahora, self._politica, ip, user_agent)
            await unidad.usuarios.guardar(usuario)
            await unidad.sesiones.agregar(sesion)
            await unidad.confirmar()
        return InicioDeSesion(
            sesion=SesionDelPanel.de(usuario, membresia), token=token, expira_en=sesion.expira_en
        )
```

`src/minutas/identidad/aplicacion/nonce_de_login.py`:

```python
"""El nonce del login: ata la credencial de Google al navegador que pidió iniciar sesión."""

from dataclasses import dataclass

from minutas.identidad.dominio.token import Token


@dataclass(frozen=True, slots=True)
class NonceDeLogin:
    """El secreto va a la cookie; su SHA-256, el `nonce`, al botón de Google."""

    secreto: Token

    @property
    def nonce(self) -> str:
        return self.secreto.hash()
```

`src/minutas/identidad/aplicacion/obtener_sesion_vigente.py`:

```python
"""Cada solicitud del panel: sesión vigente, membresía y rol, en una sola transacción."""

from datetime import datetime

from minutas.identidad.aplicacion.sesion_del_panel import SesionDelPanel
from minutas.identidad.aplicacion.unidades_de_trabajo import FabricaDeUnidadesDeIdentidad
from minutas.identidad.dominio.errores import SesionRequerida
from minutas.identidad.dominio.membresia import habilitar
from minutas.identidad.dominio.sesion import PoliticaDeSesiones
from minutas.identidad.dominio.token import Token


class ObtenerSesionVigente:
    def __init__(
        self, crear_unidad: FabricaDeUnidadesDeIdentidad, politica: PoliticaDeSesiones
    ) -> None:
        self._crear_unidad = crear_unidad
        self._politica = politica

    async def ejecutar(self, token: Token, ahora: datetime) -> SesionDelPanel:
        """Sin sesión, vencida o revocada: `SesionRequerida` (401). Sin membresía o sin un rol
        que administre: `UsuarioNoHabilitado` (403), el mismo error del login."""
        async with self._crear_unidad() as unidad:
            sesion = await unidad.sesiones.buscar_por_hash(token.hash())
            if sesion is None:
                raise SesionRequerida()
            sesion.asegurar_vigente(ahora, self._politica)
            membresia = habilitar(await unidad.membresias.obtener_por_usuario(sesion.usuario_id))
            usuario = await unidad.usuarios.obtener_por_id(sesion.usuario_id)
            if usuario is None:  # La FK de `sesiones` lo impide; el guard es para el tipo.
                raise SesionRequerida()
            usada = sesion.registrar_uso(ahora)
            if usada != sesion:
                await unidad.sesiones.guardar_uso(usada)
                await unidad.confirmar()
        return SesionDelPanel.de(usuario, membresia)
```

`src/minutas/identidad/aplicacion/repositorios.py`:

```python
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
```

`src/minutas/identidad/aplicacion/sesion_del_panel.py`:

```python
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
```

`src/minutas/identidad/aplicacion/unidades_de_trabajo.py`:

```python
"""Unidades de trabajo de Identidad: la de plataforma y la del alta de un admin."""

from collections.abc import Callable
from typing import Protocol

from minutas.compartido.aplicacion.unidad_de_trabajo import (
    UnidadDeTrabajo,
    UnidadDeTrabajoDePlataforma,
)
from minutas.compartido.dominio.local_id import LocalId
from minutas.identidad.aplicacion.repositorios import (
    LectorDeMembresias,
    RepositorioDeMembresias,
    RepositorioDeSesiones,
    RepositorioDeUsuarios,
)


class UnidadDeIdentidad(UnidadDeTrabajoDePlataforma, Protocol):
    """Sin local fijado: login, sesión y revocación. Las membresías solo se leen."""

    @property
    def usuarios(self) -> RepositorioDeUsuarios: ...

    @property
    def sesiones(self) -> RepositorioDeSesiones: ...

    @property
    def membresias(self) -> LectorDeMembresias: ...


class UnidadDelAltaDeAdmin(UnidadDeTrabajo, Protocol):
    """Con el local fijado: el usuario y su membresía se escriben juntos, o ninguno."""

    @property
    def usuarios(self) -> RepositorioDeUsuarios: ...

    @property
    def membresias(self) -> RepositorioDeMembresias: ...


type FabricaDeUnidadesDeIdentidad = Callable[[], UnidadDeIdentidad]
type FabricaDeUnidadesDelAltaDeAdmin = Callable[[LocalId], UnidadDelAltaDeAdmin]
```

`src/minutas/identidad/aplicacion/verificador_de_identidad.py`:

```python
"""Puerto del proveedor de identidad (Google)."""

from typing import Protocol

from minutas.identidad.dominio.identidad_verificada import IdentidadVerificada


class VerificadorDeIdentidad(Protocol):
    async def verificar(self, credencial: str, nonce_esperado: str) -> IdentidadVerificada:
        """Lanza `TokenInvalido` si la credencial no es válida para esta app o trae otro
        `nonce`, y `ServicioDeGoogleNoDisponible` si no se puede verificar ahora."""
        ...
```

## Paso 4: Correr los tests y ver que pasan

Run: `uv run pytest tests/unitarios/identidad/test_login_y_sesion.py -v && uv run ruff check && uv run ruff format --check && uv run mypy && uv run pytest`
Expected: PASS, ruff y mypy limpios, y la suite completa en `357 passed`

## Paso 5: Commit

```bash
git add src/minutas/identidad/aplicacion/cerrar_sesion.py src/minutas/identidad/aplicacion/crear_nonce_de_login.py src/minutas/identidad/aplicacion/generador_de_tokens.py src/minutas/identidad/aplicacion/iniciar_sesion_con_google.py src/minutas/identidad/aplicacion/nonce_de_login.py src/minutas/identidad/aplicacion/obtener_sesion_vigente.py src/minutas/identidad/aplicacion/repositorios.py src/minutas/identidad/aplicacion/sesion_del_panel.py src/minutas/identidad/aplicacion/unidades_de_trabajo.py src/minutas/identidad/aplicacion/verificador_de_identidad.py tests/soporte/identidad_en_memoria.py tests/unitarios/identidad/test_login_y_sesion.py
git commit -m "feat(identidad): nonce, login con google, sesión vigente y logout" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```
