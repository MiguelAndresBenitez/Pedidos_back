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
