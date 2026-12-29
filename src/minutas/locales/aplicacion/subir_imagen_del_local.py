"""Caso de uso del admin: subir el logo o la portada."""

from collections.abc import Awaitable, Callable
from datetime import datetime

from minutas.compartido.dominio.local_id import LocalId
from minutas.locales.aplicacion.almacen_de_imagenes import AlmacenDeImagenes
from minutas.locales.aplicacion.panel_del_local import PanelDelLocal
from minutas.locales.aplicacion.procesador_de_imagenes import ProcesadorDeImagenes
from minutas.locales.aplicacion.version_del_local import VersionDelLocal
from minutas.locales.aplicacion.vista_del_panel import VistaDelPanel
from minutas.locales.dominio.imagen import TipoDeImagen


class SubirImagenDelLocal:
    def __init__(
        self, panel: PanelDelLocal, procesador: ProcesadorDeImagenes, almacen: AlmacenDeImagenes
    ) -> None:
        self._panel = panel
        self._procesador = procesador
        self._almacen = almacen

    async def ejecutar(
        self,
        local_id: LocalId,
        esperada: VersionDelLocal,
        tipo: TipoDeImagen,
        leer_contenido: Callable[[], Awaitable[bytes]],
        ahora: datetime,
    ) -> VistaDelPanel:
        """Primero la versión y la suspensión, después leer el archivo y procesarlo: con una
        versión vieja o un local suspendido no se recibe la imagen ni se gasta CPU en Pillow.

        La escritura los vuelve a chequear, por si cambiaron mientras se procesaba. Si la
        transacción falla, el archivo queda huérfano: es aceptable, el nombre no se repite.
        """
        await self._panel.asegurar_modificable(local_id, esperada)
        contenido = await leer_contenido()
        procesada = await self._procesador.procesar(contenido, tipo.medidas_maximas)
        nombre = await self._almacen.guardar(procesada)
        return await self._panel.modificar(
            local_id, esperada, ahora, lambda local: local.cambiar_imagen(tipo, nombre)
        )
