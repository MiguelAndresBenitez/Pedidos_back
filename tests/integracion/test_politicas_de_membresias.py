from typing import Any, cast

import pytest
from sqlalchemy import CursorResult, text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from minutas.compartido.dominio.local_id import LocalId
from minutas.compartido.infraestructura.unidad_de_trabajo_sqlalchemy import (
    UnidadDeTrabajoDePlataformaSQLAlchemy,
    UnidadDeTrabajoSQLAlchemy,
)
from soporte.locales_en_base import insertar_local

pytestmark = pytest.mark.integracion

type Fabrica = async_sessionmaker[AsyncSession]

INSERTAR_USUARIO = text("INSERT INTO usuarios (id, email) VALUES (gen_random_uuid(), :email)")
INSERTAR_MEMBRESIA = text(
    "INSERT INTO membresias (usuario_id, local_id, rol) "
    "SELECT id, :local_id, 'admin' FROM usuarios WHERE email = :email"
)
CONTAR = text("SELECT count(*) FROM membresias")
BORRAR = text("DELETE FROM membresias")


async def admin_de(fabrica: Fabrica, local_id: LocalId, email: str) -> None:
    async with UnidadDeTrabajoSQLAlchemy(fabrica, local_id) as unidad:
        await unidad.sesion.execute(INSERTAR_USUARIO, {"email": email})
        await unidad.sesion.execute(
            INSERTAR_MEMBRESIA, {"local_id": local_id.valor, "email": email}
        )
        await unidad.confirmar()


async def test_leer_membresias_sin_local_fijado_ve_todas(fabrica_de_sesiones: Fabrica) -> None:
    for slug in ("local-a", "local-b"):
        local_id = await insertar_local(fabrica_de_sesiones, slug)
        await admin_de(fabrica_de_sesiones, local_id, f"admin@{slug}.com")

    async with UnidadDeTrabajoDePlataformaSQLAlchemy(fabrica_de_sesiones) as unidad:
        assert await unidad.sesion.scalar(CONTAR) == 2


async def test_escribir_membresia_sin_local_fijado_falla(fabrica_de_sesiones: Fabrica) -> None:
    local_id = await insertar_local(fabrica_de_sesiones, "local-a")
    with pytest.raises(DBAPIError, match=r"app\.local_id|type uuid"):
        async with UnidadDeTrabajoDePlataformaSQLAlchemy(fabrica_de_sesiones) as unidad:
            await unidad.sesion.execute(INSERTAR_USUARIO, {"email": "ana@ejemplo.com"})
            await unidad.sesion.execute(
                INSERTAR_MEMBRESIA, {"local_id": local_id.valor, "email": "ana@ejemplo.com"}
            )


async def test_escribir_membresia_de_otro_local_falla(fabrica_de_sesiones: Fabrica) -> None:
    propio = await insertar_local(fabrica_de_sesiones, "local-a")
    ajeno = await insertar_local(fabrica_de_sesiones, "local-b")
    with pytest.raises(DBAPIError, match="row-level security"):
        async with UnidadDeTrabajoSQLAlchemy(fabrica_de_sesiones, propio) as unidad:
            await unidad.sesion.execute(INSERTAR_USUARIO, {"email": "ana@ejemplo.com"})
            await unidad.sesion.execute(
                INSERTAR_MEMBRESIA, {"local_id": ajeno.valor, "email": "ana@ejemplo.com"}
            )


async def test_borrar_membresias_no_borra_ninguna(fabrica_de_sesiones: Fabrica) -> None:
    local_id = await insertar_local(fabrica_de_sesiones, "local-a")
    await admin_de(fabrica_de_sesiones, local_id, "ana@ejemplo.com")

    async with UnidadDeTrabajoSQLAlchemy(fabrica_de_sesiones, local_id) as unidad:
        resultado = cast(CursorResult[Any], await unidad.sesion.execute(BORRAR))
        await unidad.confirmar()

    assert resultado.rowcount == 0


INSERTAR_PENDIENTE = text("INSERT INTO usuarios (id, email) VALUES (gen_random_uuid(), :email)")
INSERTAR_VINCULADO = text(
    "INSERT INTO usuarios (id, email, google_sub) VALUES (gen_random_uuid(), :email, :sub)"
)


async def test_dos_pendientes_con_el_mismo_email_chocan(fabrica_de_sesiones: Fabrica) -> None:
    async with UnidadDeTrabajoDePlataformaSQLAlchemy(fabrica_de_sesiones) as unidad:
        await unidad.sesion.execute(INSERTAR_PENDIENTE, {"email": "ana@ejemplo.com"})
        with pytest.raises(IntegrityError, match="uq_usuarios_email_pendiente"):
            await unidad.sesion.execute(INSERTAR_PENDIENTE, {"email": "ana@ejemplo.com"})


async def test_vinculados_y_un_pendiente_pueden_compartir_email(
    fabrica_de_sesiones: Fabrica,
) -> None:
    async with UnidadDeTrabajoDePlataformaSQLAlchemy(fabrica_de_sesiones) as unidad:
        for sub in ("sub-1", "sub-2"):
            await unidad.sesion.execute(INSERTAR_VINCULADO, {"email": "ana@ej.com", "sub": sub})
        await unidad.sesion.execute(INSERTAR_PENDIENTE, {"email": "ana@ej.com"})
        await unidad.confirmar()
