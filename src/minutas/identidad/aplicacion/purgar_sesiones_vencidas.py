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
