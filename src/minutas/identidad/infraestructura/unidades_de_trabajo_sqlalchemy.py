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
