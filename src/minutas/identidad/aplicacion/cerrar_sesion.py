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
