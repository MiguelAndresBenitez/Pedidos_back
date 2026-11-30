# Tarea 7: Alta de admin, revocar y purgar sesiones

**Archivos:**
- Crear: `src/minutas/identidad/aplicacion/dar_de_alta_admin.py`
- Crear: `src/minutas/identidad/aplicacion/locales_de_la_plataforma.py`
- Crear: `src/minutas/identidad/aplicacion/purgar_sesiones_vencidas.py`
- Crear: `src/minutas/identidad/aplicacion/revocar_sesiones.py`
- Test: `tests/unitarios/identidad/test_casos_del_owner.py`

---

## Decisiones de diseño

**Alta de admin atómica:** `DarDeAltaAdmin` resuelve el slug con el puerto `LocalesDeLaPlataforma` (Identidad no importa Locales; el adaptador va en la composición, tarea 13) y, en la unidad con ese local fijado, crea el usuario pendiente y su membresía en la misma transacción: o quedan los dos, o ninguno.
- Un pendiente con el mismo email es `AdminYaInvitado` (409). Un email que ya tiene un usuario vinculado sí se puede invitar: la dirección pudo pasar a otra persona.

**Revocar:** `ejecutar_por_email` borra las sesiones del único usuario con ese email; si varios vinculados lo comparten, `EmailRepetido` pide el id (`ejecutar_por_id`). Devuelve `SesionesRevocadas(usuario_id, cantidad)`: la consola registra el id, que no es un dato personal.

**Purgar:** `PurgarSesionesVencidas` borra las vencidas por cualquiera de los dos topes. La consola lo expone para cron (tarea 18).

---

## Paso 1: Escribir el test que falla

`tests/unitarios/identidad/test_casos_del_owner.py`:

```python
from datetime import UTC, datetime, timedelta

import pytest

from minutas.compartido.dominio.errores import NoEncontrado
from minutas.compartido.dominio.local_id import LocalId
from minutas.identidad.aplicacion.dar_de_alta_admin import DarDeAltaAdmin
from minutas.identidad.aplicacion.purgar_sesiones_vencidas import PurgarSesionesVencidas
from minutas.identidad.aplicacion.revocar_sesiones import RevocarSesiones, SesionesRevocadas
from minutas.identidad.dominio.email import Email
from minutas.identidad.dominio.errores import AdminYaInvitado, EmailRepetido, UsuarioNoEncontrado
from minutas.identidad.dominio.sesion import PoliticaDeSesiones, Sesion
from minutas.identidad.dominio.token import Token
from minutas.identidad.dominio.usuario import UsuarioSinVincular, UsuarioVinculado
from minutas.identidad.dominio.usuario_id import UsuarioId
from soporte.identidad_en_memoria import BaseDeIdentidadEnMemoria

AHORA = datetime(2026, 11, 13, 12, 0, tzinfo=UTC)
POLITICA = PoliticaDeSesiones(
    inactividad_maxima=timedelta(days=7), duracion_maxima=timedelta(days=30)
)
LOCAL = LocalId.generar()
ANA = Email("ana@ejemplo.com")


class LocalesFijos:
    async def obtener_local_id_por_slug(self, slug: str) -> LocalId:
        if slug != "la-esquina":
            raise NoEncontrado(f"No hay un local con el slug '{slug}'")
        return LOCAL


@pytest.fixture
def base() -> BaseDeIdentidadEnMemoria:
    return BaseDeIdentidadEnMemoria()


def alta(base: BaseDeIdentidadEnMemoria) -> DarDeAltaAdmin:
    return DarDeAltaAdmin(LocalesFijos(), base.crear_unidad_del_alta)


def vincular(base: BaseDeIdentidadEnMemoria, email: Email, sub: str) -> UsuarioId:
    usuario = UsuarioVinculado(id=UsuarioId.generar(), email=email, sub=sub)
    base.estado.usuarios[usuario.id] = usuario
    return usuario.id


def iniciar_sesion(base: BaseDeIdentidadEnMemoria, usuario_id: UsuarioId, cuando: datetime) -> None:
    sesion = Sesion.iniciar(usuario_id, Token(f"t-{cuando}"), cuando, POLITICA)
    base.estado.sesiones[sesion.id] = sesion


async def test_dar_de_alta_admin_crea_usuario_pendiente_y_membresia(
    base: BaseDeIdentidadEnMemoria,
) -> None:
    membresia = await alta(base).ejecutar("la-esquina", ANA)

    assert membresia.local_id == LOCAL
    [usuario] = base.estado.usuarios.values()
    assert usuario == UsuarioSinVincular(id=membresia.usuario_id, email=ANA)
    assert base.estado.membresias[usuario.id] == membresia


async def test_dar_de_alta_admin_con_una_invitacion_pendiente_falla(
    base: BaseDeIdentidadEnMemoria,
) -> None:
    await alta(base).ejecutar("la-esquina", ANA)

    with pytest.raises(AdminYaInvitado):
        await alta(base).ejecutar("la-esquina", ANA)
    assert len(base.estado.usuarios) == 1


async def test_dar_de_alta_admin_con_el_email_de_un_vinculado_invita_a_otro_usuario(
    base: BaseDeIdentidadEnMemoria,
) -> None:
    vincular(base, ANA, "sub-viejo")

    await alta(base).ejecutar("la-esquina", ANA)

    assert len(base.estado.usuarios) == 2


async def test_dar_de_alta_admin_de_un_local_inexistente_no_crea_nada(
    base: BaseDeIdentidadEnMemoria,
) -> None:
    with pytest.raises(NoEncontrado):
        await alta(base).ejecutar("otro", ANA)
    assert base.estado.usuarios == {}


async def test_revocar_sesiones_por_email_borra_todas_las_del_usuario(
    base: BaseDeIdentidadEnMemoria,
) -> None:
    ana = vincular(base, ANA, "sub-ana")
    iniciar_sesion(base, ana, AHORA)
    iniciar_sesion(base, ana, AHORA + timedelta(hours=1))

    revocadas = await RevocarSesiones(base.crear_unidad).ejecutar_por_email(ANA)
    assert revocadas == SesionesRevocadas(ana, 2)
    assert base.estado.sesiones == {}


async def test_revocar_sesiones_con_email_repetido_pide_el_id(
    base: BaseDeIdentidadEnMemoria,
) -> None:
    vincular(base, ANA, "sub-1")
    otra = vincular(base, ANA, "sub-2")
    iniciar_sesion(base, otra, AHORA)
    revocar = RevocarSesiones(base.crear_unidad)

    with pytest.raises(EmailRepetido):
        await revocar.ejecutar_por_email(ANA)
    assert (await revocar.ejecutar_por_id(otra)).cantidad == 1


async def test_revocar_sesiones_de_alguien_que_no_existe_falla(
    base: BaseDeIdentidadEnMemoria,
) -> None:
    revocar = RevocarSesiones(base.crear_unidad)

    with pytest.raises(UsuarioNoEncontrado):
        await revocar.ejecutar_por_email(ANA)
    with pytest.raises(UsuarioNoEncontrado):
        await revocar.ejecutar_por_id(UsuarioId.generar())


async def test_purgar_sesiones_vencidas_deja_las_vigentes(base: BaseDeIdentidadEnMemoria) -> None:
    ana = vincular(base, ANA, "sub-ana")
    iniciar_sesion(base, ana, AHORA - timedelta(days=8))
    iniciar_sesion(base, ana, AHORA - timedelta(days=1))

    assert await PurgarSesionesVencidas(base.crear_unidad, POLITICA).ejecutar(AHORA) == 1
    assert len(base.estado.sesiones) == 1
```

## Paso 2: Correr el test y ver que falla

Run: `uv run pytest tests/unitarios/identidad/test_casos_del_owner.py -v`
Expected: FAIL con `ModuleNotFoundError: No module named 'minutas.identidad.aplicacion.dar_de_alta_admin'`

## Paso 3: Implementación

`src/minutas/identidad/aplicacion/dar_de_alta_admin.py`:

```python
"""Caso de uso del owner: invita a un email como admin de un local."""

from minutas.identidad.aplicacion.locales_de_la_plataforma import LocalesDeLaPlataforma
from minutas.identidad.aplicacion.unidades_de_trabajo import FabricaDeUnidadesDelAltaDeAdmin
from minutas.identidad.dominio.email import Email
from minutas.identidad.dominio.membresia import Membresia
from minutas.identidad.dominio.usuario import invitar_usuario


class DarDeAltaAdmin:
    def __init__(
        self, locales: LocalesDeLaPlataforma, crear_unidad: FabricaDeUnidadesDelAltaDeAdmin
    ) -> None:
        self._locales = locales
        self._crear_unidad = crear_unidad

    async def ejecutar(self, slug: str, email: Email) -> Membresia:
        """Usuario pendiente y membresía en una sola transacción: o quedan los dos, o ninguno.

        Lanza `AdminYaInvitado` si ya hay un pendiente con ese email. Un email que ya tiene
        un usuario vinculado sí se puede invitar: la dirección pudo pasar a otra persona.
        """
        local_id = await self._locales.obtener_local_id_por_slug(slug)
        usuario = invitar_usuario(email)
        membresia = Membresia(usuario.id, local_id)
        async with self._crear_unidad(local_id) as unidad:
            await unidad.usuarios.agregar(usuario)
            await unidad.membresias.agregar(membresia)
            await unidad.confirmar()
        return membresia
```

`src/minutas/identidad/aplicacion/locales_de_la_plataforma.py`:

```python
"""Puerto con el que Identidad pregunta por un local sin importar el contexto Locales."""

from typing import Protocol

from minutas.compartido.dominio.local_id import LocalId


class LocalesDeLaPlataforma(Protocol):
    async def obtener_local_id_por_slug(self, slug: str) -> LocalId:
        """Lanza un `NoEncontrado` si no hay un local con ese slug."""
        ...
```

`src/minutas/identidad/aplicacion/purgar_sesiones_vencidas.py`:

```python
"""Caso de uso del owner (cron): borra las sesiones que ya vencieron."""

from datetime import datetime

from minutas.identidad.aplicacion.unidades_de_trabajo import FabricaDeUnidadesDeIdentidad
from minutas.identidad.dominio.sesion import PoliticaDeSesiones


class PurgarSesionesVencidas:
    def __init__(
        self, crear_unidad: FabricaDeUnidadesDeIdentidad, politica: PoliticaDeSesiones
    ) -> None:
        self._crear_unidad = crear_unidad
        self._politica = politica

    async def ejecutar(self, ahora: datetime) -> int:
        async with self._crear_unidad() as unidad:
            cantidad = await unidad.sesiones.eliminar_vencidas(ahora, self._politica)
            await unidad.confirmar()
        return cantidad
```

`src/minutas/identidad/aplicacion/revocar_sesiones.py`:

```python
"""Caso de uso del owner: cierra todas las sesiones de un usuario."""

from dataclasses import dataclass

from minutas.identidad.aplicacion.unidades_de_trabajo import FabricaDeUnidadesDeIdentidad
from minutas.identidad.dominio.email import Email
from minutas.identidad.dominio.errores import EmailRepetido, UsuarioNoEncontrado
from minutas.identidad.dominio.usuario_id import UsuarioId


@dataclass(frozen=True, slots=True)
class SesionesRevocadas:
    """El id (no es un dato personal) queda en el log de la consola; el email, no."""

    usuario_id: UsuarioId
    cantidad: int


class RevocarSesiones:
    def __init__(self, crear_unidad: FabricaDeUnidadesDeIdentidad) -> None:
        self._crear_unidad = crear_unidad

    async def ejecutar_por_email(self, email: Email) -> SesionesRevocadas:
        """Si varios usuarios vinculados comparten el email, pide el id."""
        async with self._crear_unidad() as unidad:
            usuarios = await unidad.usuarios.listar_por_email(email)
            if not usuarios:
                raise UsuarioNoEncontrado(f"No hay un usuario con el email {email}")
            if len(usuarios) > 1:
                ids = ", ".join(str(usuario.id) for usuario in usuarios)
                raise EmailRepetido(f"Varios usuarios tienen ese email; indicá el id: {ids}")
            usuario_id = usuarios[0].id
            cantidad = await unidad.sesiones.eliminar_de_usuario(usuario_id)
            await unidad.confirmar()
        return SesionesRevocadas(usuario_id, cantidad)

    async def ejecutar_por_id(self, usuario_id: UsuarioId) -> SesionesRevocadas:
        async with self._crear_unidad() as unidad:
            if await unidad.usuarios.obtener_por_id(usuario_id) is None:
                raise UsuarioNoEncontrado(f"No hay un usuario con el id {usuario_id}")
            cantidad = await unidad.sesiones.eliminar_de_usuario(usuario_id)
            await unidad.confirmar()
        return SesionesRevocadas(usuario_id, cantidad)
```

## Paso 4: Correr los tests y ver que pasan

Run: `uv run pytest tests/unitarios/identidad/test_casos_del_owner.py -v && uv run ruff check && uv run ruff format --check && uv run mypy && uv run pytest`
Expected: PASS, ruff y mypy limpios, y la suite completa en `365 passed`

## Paso 5: Commit

```bash
git add src/minutas/identidad/aplicacion/dar_de_alta_admin.py src/minutas/identidad/aplicacion/locales_de_la_plataforma.py src/minutas/identidad/aplicacion/purgar_sesiones_vencidas.py src/minutas/identidad/aplicacion/revocar_sesiones.py tests/unitarios/identidad/test_casos_del_owner.py
git commit -m "feat(identidad): alta de admin, revocar y purgar sesiones" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```
