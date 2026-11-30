"""Alta mínima de un local con SQL crudo, para los tests de integración de otros contextos."""

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from minutas.compartido.dominio.local_id import LocalId
from minutas.compartido.infraestructura.unidad_de_trabajo_sqlalchemy import (
    UnidadDeTrabajoSQLAlchemy,
)

INSERTAR_LOCAL = text(
    "INSERT INTO locales (id, slug, nombre, whatsapp, color, ofrece_delivery, ofrece_retiro, "
    "zona_horaria, hora_de_corte, estado, version) VALUES (:id, :slug, 'Local', "
    "'5493515123456', '#000000', true, false, 'UTC', '06:00', 'activo', 0)"
)


async def insertar_local(fabrica: async_sessionmaker[AsyncSession], slug: str) -> LocalId:
    """Con el local fijado: la política `alta_propia` lo exige."""
    local_id = LocalId.generar()
    async with UnidadDeTrabajoSQLAlchemy(fabrica, local_id) as unidad:
        await unidad.sesion.execute(INSERTAR_LOCAL, {"id": local_id.valor, "slug": slug})
        await unidad.confirmar()
    return local_id
