# Tarea 9: Repositorios y unidades de trabajo de Identidad

**Archivos:**
- Crear: `src/minutas/identidad/infraestructura/repositorios_sqlalchemy.py`
- Crear: `src/minutas/identidad/infraestructura/unidades_de_trabajo_sqlalchemy.py`
- Test: `tests/integracion/test_repositorios_de_identidad.py`

---

## Decisiones de diseño

**Buscar por `sub` y después entre pendientes, en una consulta:** `WHERE google_sub = :sub OR (google_sub IS NULL AND email = :email) ORDER BY (google_sub = :sub) DESC NULLS LAST LIMIT 1`. El `NULLS LAST` importa: con `google_sub` nulo la comparación da NULL, y `DESC` pone los NULL primero. Ningún flujo busca vinculados por email.

**El mapper elige la variante con el `sub` guardado** (nulo: pendiente), y de vuelta usa un `match` exhaustivo sobre la variante.

**Último uso sin pisarse:** `UPDATE ... WHERE id = :id AND ultimo_uso_en <= :nuevo - interval '1 hour'`, y `guardar_uso` devuelve si escribió. De dos solicitudes simultáneas, la segunda reevalúa la condición después del commit de la primera y no escribe: el test lo verifica con los dos resultados. La regla del dominio evita la escritura casi siempre; la del SQL es la garantía.

**La purga repite en SQL la vigencia del dominio** (`expira_en <= ahora OR ultimo_uso_en <= ahora - inactividad`); un test con los bordes de `Sesion.esta_vigente` fija que coinciden.

**`agregar` traduce el índice de email pendiente** a `AdminYaInvitado` por el nombre de la restricción (`viola_restriccion`), como `SlugEnUso` en la 1a.

---

## Paso 1: Escribir el test que falla

`tests/integracion/test_repositorios_de_identidad.py`:

```python
import asyncio
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from minutas.compartido.dominio.local_id import LocalId
from minutas.identidad.dominio.email import Email
from minutas.identidad.dominio.errores import AdminYaInvitado
from minutas.identidad.dominio.identidad_verificada import IdentidadVerificada
from minutas.identidad.dominio.membresia import Membresia
from minutas.identidad.dominio.sesion import PoliticaDeSesiones, Sesion
from minutas.identidad.dominio.token import Token
from minutas.identidad.dominio.usuario import (
    UsuarioSinVincular,
    UsuarioVinculado,
    invitar_usuario,
)
from minutas.identidad.dominio.usuario_id import UsuarioId
from minutas.identidad.infraestructura.unidades_de_trabajo_sqlalchemy import (
    UnidadDeIdentidadSQLAlchemy,
    UnidadDelAltaDeAdminSQLAlchemy,
)
from soporte.locales_en_base import insertar_local

pytestmark = pytest.mark.integracion

type Fabrica = async_sessionmaker[AsyncSession]

AHORA = datetime(2026, 11, 13, 12, 0, tzinfo=UTC)
POLITICA = PoliticaDeSesiones(
    inactividad_maxima=timedelta(days=7), duracion_maxima=timedelta(days=30)
)
ANA = Email("ana@ejemplo.com")


async def invitar(fabrica: Fabrica, local_id: LocalId, email: Email) -> UsuarioSinVincular:
    usuario = invitar_usuario(email)
    async with UnidadDelAltaDeAdminSQLAlchemy(fabrica, local_id) as unidad:
        await unidad.usuarios.agregar(usuario)
        await unidad.membresias.agregar(Membresia(usuario.id, local_id))
        await unidad.confirmar()
    return usuario


async def vincular(fabrica: Fabrica, usuario: UsuarioSinVincular, sub: str) -> UsuarioVinculado:
    vinculado = usuario.ingresar_con(IdentidadVerificada(sub, usuario.email))
    async with UnidadDeIdentidadSQLAlchemy(fabrica) as unidad:
        await unidad.usuarios.guardar(vinculado)
        await unidad.confirmar()
    return vinculado


async def test_obtener_por_identidad_prioriza_el_sub_sobre_un_pendiente(
    fabrica_de_sesiones: Fabrica,
) -> None:
    local_id = await insertar_local(fabrica_de_sesiones, "local-a")
    ana = await vincular(
        fabrica_de_sesiones, await invitar(fabrica_de_sesiones, local_id, ANA), "s1"
    )
    beto = Email("beto@ejemplo.com")
    otro_local = await insertar_local(fabrica_de_sesiones, "local-b")
    await invitar(fabrica_de_sesiones, otro_local, beto)

    async with UnidadDeIdentidadSQLAlchemy(fabrica_de_sesiones) as unidad:
        encontrado = await unidad.usuarios.obtener_por_identidad(IdentidadVerificada("s1", beto))

    assert encontrado == ana


async def test_obtener_por_identidad_no_busca_vinculados_por_email(
    fabrica_de_sesiones: Fabrica,
) -> None:
    local_id = await insertar_local(fabrica_de_sesiones, "local-a")
    await vincular(fabrica_de_sesiones, await invitar(fabrica_de_sesiones, local_id, ANA), "s1")

    async with UnidadDeIdentidadSQLAlchemy(fabrica_de_sesiones) as unidad:
        encontrado = await unidad.usuarios.obtener_por_identidad(IdentidadVerificada("s2", ANA))

    assert encontrado is None


async def test_invitar_dos_veces_el_mismo_email_pendiente_falla_sin_dejar_nada(
    fabrica_de_sesiones: Fabrica,
) -> None:
    local_a = await insertar_local(fabrica_de_sesiones, "local-a")
    local_b = await insertar_local(fabrica_de_sesiones, "local-b")
    await invitar(fabrica_de_sesiones, local_a, ANA)

    with pytest.raises(AdminYaInvitado):
        await invitar(fabrica_de_sesiones, local_b, ANA)

    async with UnidadDeIdentidadSQLAlchemy(fabrica_de_sesiones) as unidad:
        assert len(await unidad.usuarios.listar_por_email(ANA)) == 1


async def test_el_alta_es_atomica_si_falla_la_membresia_no_queda_el_usuario(
    fabrica_de_sesiones: Fabrica,
) -> None:
    propio = await insertar_local(fabrica_de_sesiones, "local-a")
    ajeno = await insertar_local(fabrica_de_sesiones, "local-b")
    usuario = invitar_usuario(ANA)

    with pytest.raises(Exception, match="row-level security"):
        async with UnidadDelAltaDeAdminSQLAlchemy(fabrica_de_sesiones, propio) as unidad:
            await unidad.usuarios.agregar(usuario)
            await unidad.membresias.agregar(Membresia(usuario.id, ajeno))
            await unidad.confirmar()

    async with UnidadDeIdentidadSQLAlchemy(fabrica_de_sesiones) as unidad:
        assert await unidad.usuarios.obtener_por_id(usuario.id) is None


async def test_el_ultimo_uso_no_se_pisa_con_dos_solicitudes_a_la_vez(
    fabrica_de_sesiones: Fabrica,
) -> None:
    local_id = await insertar_local(fabrica_de_sesiones, "local-a")
    ana = await invitar(fabrica_de_sesiones, local_id, ANA)
    token = Token("token-de-ana")
    sesion = Sesion.iniciar(ana.id, token, AHORA, POLITICA, "1.2.3.4", "Firefox")
    async with UnidadDeIdentidadSQLAlchemy(fabrica_de_sesiones) as unidad:
        await unidad.sesiones.agregar(sesion)
        await unidad.confirmar()

    async def usar(cuando: datetime) -> bool:
        async with UnidadDeIdentidadSQLAlchemy(fabrica_de_sesiones) as unidad:
            escribio = await unidad.sesiones.guardar_uso(sesion.registrar_uso(cuando))
            await unidad.confirmar()
        return escribio

    una_hora = AHORA + timedelta(hours=1)
    escrituras = await asyncio.gather(usar(una_hora + timedelta(minutes=5)), usar(una_hora))

    assert sorted(escrituras) == [False, True]

    async with UnidadDeIdentidadSQLAlchemy(fabrica_de_sesiones) as unidad:
        leida = await unidad.sesiones.buscar_por_hash(token.hash())
    assert leida is not None
    assert leida.ultimo_uso_en in {una_hora, una_hora + timedelta(minutes=5)}
    assert leida.ip == "1.2.3.4"


async def test_eliminar_vencidas_y_de_usuario_devuelven_cuantas_borraron(
    fabrica_de_sesiones: Fabrica,
) -> None:
    local_id = await insertar_local(fabrica_de_sesiones, "local-a")
    ana = await invitar(fabrica_de_sesiones, local_id, ANA)
    async with UnidadDeIdentidadSQLAlchemy(fabrica_de_sesiones) as unidad:
        for dias, valor in ((8, "vieja"), (1, "nueva-1"), (0, "nueva-2")):
            cuando = AHORA - timedelta(days=dias)
            await unidad.sesiones.agregar(Sesion.iniciar(ana.id, Token(valor), cuando, POLITICA))
        assert await unidad.sesiones.eliminar_vencidas(AHORA, POLITICA) == 1
        assert await unidad.sesiones.eliminar_de_usuario(ana.id) == 2
        assert await unidad.sesiones.eliminar_de_usuario(UsuarioId.generar()) == 0
        await unidad.confirmar()


@pytest.mark.parametrize(
    ("creada", "usada", "ahora"),
    [
        (AHORA, AHORA, AHORA + timedelta(days=7) - timedelta(seconds=1)),
        (AHORA, AHORA, AHORA + timedelta(days=7)),
        (AHORA, AHORA + timedelta(days=29), AHORA + timedelta(days=30) - timedelta(seconds=1)),
        (AHORA, AHORA + timedelta(days=29), AHORA + timedelta(days=30)),
    ],
    ids=["antes de la inactividad", "en la inactividad", "antes del tope", "en el tope"],
)
async def test_eliminar_vencidas_coincide_con_la_vigencia_del_dominio(
    fabrica_de_sesiones: Fabrica, creada: datetime, usada: datetime, ahora: datetime
) -> None:
    local_id = await insertar_local(fabrica_de_sesiones, "local-a")
    ana = await invitar(fabrica_de_sesiones, local_id, ANA)
    sesion = Sesion.iniciar(ana.id, Token("t"), creada, POLITICA).registrar_uso(usada)
    async with UnidadDeIdentidadSQLAlchemy(fabrica_de_sesiones) as unidad:
        await unidad.sesiones.agregar(sesion)
        borradas = await unidad.sesiones.eliminar_vencidas(ahora, POLITICA)

    assert borradas == (0 if sesion.esta_vigente(ahora, POLITICA) else 1)
```

## Paso 2: Correr el test y ver que falla

Run: `uv run pytest tests/integracion/test_repositorios_de_identidad.py -v`
Expected: FAIL con `ModuleNotFoundError: No module named 'minutas.identidad.infraestructura.unidades_de_trabajo_sqlalchemy'`

## Paso 3: Implementación

`src/minutas/identidad/infraestructura/repositorios_sqlalchemy.py`:

```python
"""Repositorios de Identidad sobre SQLAlchemy Core, con mapeo explícito fila ↔ dominio."""

from datetime import datetime
from typing import Any, cast

from sqlalchemy import CursorResult, Executable, RowMapping, delete, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from minutas.compartido.dominio.local_id import LocalId
from minutas.compartido.infraestructura.errores_de_base import viola_restriccion
from minutas.identidad.dominio.email import Email
from minutas.identidad.dominio.errores import AdminYaInvitado
from minutas.identidad.dominio.identidad_verificada import IdentidadVerificada
from minutas.identidad.dominio.membresia import Membresia, Rol
from minutas.identidad.dominio.sesion import (
    INTERVALO_DE_REGISTRO_DE_USO,
    PoliticaDeSesiones,
    Sesion,
    SesionId,
)
from minutas.identidad.dominio.usuario import Usuario, UsuarioSinVincular, UsuarioVinculado
from minutas.identidad.dominio.usuario_id import UsuarioId
from minutas.identidad.infraestructura.tablas import MEMBRESIAS, SESIONES, USUARIOS

RESTRICCION_DE_EMAIL_PENDIENTE = "uq_usuarios_email_pendiente"


def _usuario(fila: RowMapping) -> Usuario:
    """Mapper: el `sub` guardado elige la variante."""
    usuario_id, email, sub = UsuarioId(fila["id"]), Email(fila["email"]), fila["google_sub"]
    return (
        UsuarioSinVincular(id=usuario_id, email=email)
        if sub is None
        else UsuarioVinculado(id=usuario_id, email=email, sub=sub)
    )


def _sub(usuario: Usuario) -> str | None:
    """Mapper (dominio → fila): solo el vinculado tiene `sub`."""
    match usuario:
        case UsuarioVinculado(sub=sub):
            return sub
        case UsuarioSinVincular():
            return None


class UsuariosSQLAlchemy:
    def __init__(self, sesion: AsyncSession) -> None:
        self._sesion = sesion

    async def obtener_por_identidad(self, identidad: IdentidadVerificada) -> Usuario | None:
        """El vinculado con ese `sub` gana; si no hay, el pendiente con ese email."""
        por_sub = USUARIOS.c.google_sub == identidad.sub
        pendiente = (USUARIOS.c.google_sub.is_(None)) & (USUARIOS.c.email == identidad.email.valor)
        consulta = (
            select(USUARIOS)
            .where(or_(por_sub, pendiente))
            # Con `google_sub` nulo la comparación da NULL, y DESC pone los NULL primero.
            .order_by(por_sub.desc().nulls_last())
            .limit(1)
        )
        fila = (await self._sesion.execute(consulta)).mappings().first()
        return None if fila is None else _usuario(fila)

    async def obtener_por_id(self, usuario_id: UsuarioId) -> Usuario | None:
        consulta = select(USUARIOS).where(USUARIOS.c.id == usuario_id.valor)
        fila = (await self._sesion.execute(consulta)).mappings().first()
        return None if fila is None else _usuario(fila)

    async def listar_por_email(self, email: Email) -> list[Usuario]:
        consulta = select(USUARIOS).where(USUARIOS.c.email == email.valor).order_by(USUARIOS.c.id)
        return [_usuario(fila) for fila in (await self._sesion.execute(consulta)).mappings()]

    async def agregar(self, usuario: Usuario) -> None:
        sentencia = insert(USUARIOS).values(
            id=usuario.id.valor, email=usuario.email.valor, google_sub=_sub(usuario)
        )
        try:
            await self._sesion.execute(sentencia)
        except IntegrityError as error:
            if viola_restriccion(error, RESTRICCION_DE_EMAIL_PENDIENTE):
                raise AdminYaInvitado("Ese email ya tiene una invitación pendiente") from error
            raise

    async def guardar(self, usuario: Usuario) -> None:
        await self._sesion.execute(
            update(USUARIOS)
            .where(USUARIOS.c.id == usuario.id.valor)
            .values(email=usuario.email.valor, google_sub=_sub(usuario))
        )


def _sesion(fila: RowMapping) -> Sesion:
    return Sesion(
        id=SesionId(fila["id"]),
        usuario_id=UsuarioId(fila["usuario_id"]),
        hash_del_token=fila["hash_del_token"],
        creada_en=fila["creada_en"],
        ultimo_uso_en=fila["ultimo_uso_en"],
        expira_en=fila["expira_en"],
        ip=None if fila["ip"] is None else str(fila["ip"]),
        user_agent=fila["user_agent"],
    )


class SesionesSQLAlchemy:
    def __init__(self, sesion: AsyncSession) -> None:
        self._sesion = sesion

    async def agregar(self, sesion: Sesion) -> None:
        await self._sesion.execute(
            insert(SESIONES).values(
                id=sesion.id.valor,
                usuario_id=sesion.usuario_id.valor,
                hash_del_token=sesion.hash_del_token,
                creada_en=sesion.creada_en,
                ultimo_uso_en=sesion.ultimo_uso_en,
                expira_en=sesion.expira_en,
                ip=sesion.ip,
                user_agent=sesion.user_agent,
            )
        )

    async def buscar_por_hash(self, hash_del_token: str) -> Sesion | None:
        consulta = select(SESIONES).where(SESIONES.c.hash_del_token == hash_del_token)
        fila = (await self._sesion.execute(consulta)).mappings().first()
        return None if fila is None else _sesion(fila)

    async def guardar_uso(self, sesion: Sesion) -> bool:
        """La condición está en el `UPDATE`: de dos solicitudes simultáneas, escribe una."""
        sentencia = (
            update(SESIONES)
            .where(
                SESIONES.c.id == sesion.id.valor,
                SESIONES.c.ultimo_uso_en <= sesion.ultimo_uso_en - INTERVALO_DE_REGISTRO_DE_USO,
            )
            .values(ultimo_uso_en=sesion.ultimo_uso_en)
        )
        return await self._contar(sentencia) == 1

    async def eliminar_por_hash(self, hash_del_token: str) -> None:
        await self._sesion.execute(
            delete(SESIONES).where(SESIONES.c.hash_del_token == hash_del_token)
        )

    async def eliminar_de_usuario(self, usuario_id: UsuarioId) -> int:
        return await self._contar(delete(SESIONES).where(SESIONES.c.usuario_id == usuario_id.valor))

    async def eliminar_vencidas(self, ahora: datetime, politica: PoliticaDeSesiones) -> int:
        """Las dos condiciones de `Sesion.esta_vigente`, en SQL: un test fija que coinciden."""
        vencidas = or_(
            SESIONES.c.expira_en <= ahora,
            SESIONES.c.ultimo_uso_en <= ahora - politica.inactividad_maxima,
        )
        return await self._contar(delete(SESIONES).where(vencidas))

    async def _contar(self, sentencia: Executable) -> int:
        """Filas que tocó la sentencia."""
        resultado = cast(CursorResult[Any], await self._sesion.execute(sentencia))
        return resultado.rowcount


def _membresia(fila: RowMapping) -> Membresia:
    return Membresia(UsuarioId(fila["usuario_id"]), LocalId(fila["local_id"]), Rol(fila["rol"]))


class MembresiasSQLAlchemy:
    def __init__(self, sesion: AsyncSession) -> None:
        self._sesion = sesion

    async def obtener_por_usuario(self, usuario_id: UsuarioId) -> Membresia | None:
        consulta = select(MEMBRESIAS).where(MEMBRESIAS.c.usuario_id == usuario_id.valor)
        fila = (await self._sesion.execute(consulta)).mappings().first()
        return None if fila is None else _membresia(fila)

    async def agregar(self, membresia: Membresia) -> None:
        await self._sesion.execute(
            insert(MEMBRESIAS).values(
                usuario_id=membresia.usuario_id.valor,
                local_id=membresia.local_id.valor,
                rol=membresia.rol.value,
            )
        )
```

`src/minutas/identidad/infraestructura/unidades_de_trabajo_sqlalchemy.py`:

```python
"""Adaptadores de las unidades de trabajo de Identidad."""

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from minutas.compartido.dominio.local_id import LocalId
from minutas.compartido.infraestructura.unidad_de_trabajo_sqlalchemy import (
    UnidadDeTrabajoDePlataformaSQLAlchemy,
    UnidadDeTrabajoSQLAlchemy,
)
from minutas.identidad.infraestructura.repositorios_sqlalchemy import (
    MembresiasSQLAlchemy,
    SesionesSQLAlchemy,
    UsuariosSQLAlchemy,
)


class UnidadDeIdentidadSQLAlchemy(UnidadDeTrabajoDePlataformaSQLAlchemy):
    """Sin local fijado: `usuarios` y `sesiones` no tienen RLS y `membresias` se lee abierta."""

    def __init__(self, fabrica_de_sesiones: async_sessionmaker[AsyncSession]) -> None:
        super().__init__(fabrica_de_sesiones)
        self.usuarios = UsuariosSQLAlchemy(self.sesion)
        self.sesiones = SesionesSQLAlchemy(self.sesion)
        self.membresias = MembresiasSQLAlchemy(self.sesion)


class UnidadDelAltaDeAdminSQLAlchemy(UnidadDeTrabajoSQLAlchemy):
    """Fija `app.local_id`: la política de `membresias` solo deja escribir las de ese local."""

    def __init__(
        self, fabrica_de_sesiones: async_sessionmaker[AsyncSession], local_id: LocalId
    ) -> None:
        super().__init__(fabrica_de_sesiones, local_id)
        self.usuarios = UsuariosSQLAlchemy(self.sesion)
        self.membresias = MembresiasSQLAlchemy(self.sesion)
```

## Paso 4: Correr los tests y ver que pasan

Run: `uv run pytest tests/integracion/test_repositorios_de_identidad.py -v && uv run ruff check && uv run ruff format --check && uv run mypy && uv run pytest`
Expected: PASS, ruff y mypy limpios, y la suite completa en `381 passed`

## Paso 5: Commit

```bash
git add src/minutas/identidad/infraestructura/repositorios_sqlalchemy.py src/minutas/identidad/infraestructura/unidades_de_trabajo_sqlalchemy.py tests/integracion/test_repositorios_de_identidad.py
git commit -m "feat(identidad): repositorios y unidades de trabajo sobre sqlalchemy" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```
