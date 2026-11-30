"""Motor y fábrica de sesiones de SQLAlchemy sobre asyncpg."""

from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)


def crear_motor(url: str) -> AsyncEngine:
    """`hide_parameters`: un error de base no muestra los valores (emails, tokens) en los logs."""
    return create_async_engine(url, pool_pre_ping=True, hide_parameters=True)


def crear_fabrica_de_sesiones(motor: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(motor, expire_on_commit=False)
