"""Lo que repiten los casos de uso del panel: leer o modificar el local y armar su vista."""

from collections.abc import Callable
from datetime import datetime

from minutas.compartido.dominio.local_id import LocalId
from minutas.locales.aplicacion.almacen_de_imagenes import AlmacenDeImagenes
from minutas.locales.aplicacion.unidades_de_trabajo import FabricaDeUnidadesDelLocal
from minutas.locales.aplicacion.version_del_local import VersionDelLocal
from minutas.locales.aplicacion.vista_del_panel import VistaDelPanel, crear_vista_del_panel
from minutas.locales.dominio.local import Local


class PanelDelLocal:
    def __init__(self, crear_unidad: FabricaDeUnidadesDelLocal, almacen: AlmacenDeImagenes) -> None:
        self._crear_unidad = crear_unidad
        self._almacen = almacen

    async def ver(self, local_id: LocalId, ahora: datetime) -> VistaDelPanel:
        async with self._crear_unidad(local_id) as unidad:
            local = await unidad.locales.obtener()
            version = unidad.locales.version()
        return self._vista(local, version, ahora)

    async def asegurar_modificable(self, local_id: LocalId, esperada: VersionDelLocal) -> None:
        """Lectura previa a un trabajo caro (procesar una imagen): versión y suspensión."""
        async with self._crear_unidad(local_id) as unidad:
            local = await unidad.locales.obtener(esperada)
        local.asegurar_modificable()

    async def modificar(
        self,
        local_id: LocalId,
        esperada: VersionDelLocal,
        ahora: datetime,
        cambio: Callable[[Local], object],
    ) -> VistaDelPanel:
        """Aplica el cambio en una transacción si el local sigue en la versión que vio el panel."""
        async with self._crear_unidad(local_id) as unidad:
            local = await unidad.locales.obtener(esperada)
            cambio(local)
            await unidad.locales.guardar(local)
            await unidad.confirmar()
            version = unidad.locales.version()
        return self._vista(local, version, ahora)

    def _vista(self, local: Local, version: VersionDelLocal, ahora: datetime) -> VistaDelPanel:
        return crear_vista_del_panel(local, version, ahora, self._almacen.obtener_url_publica)
