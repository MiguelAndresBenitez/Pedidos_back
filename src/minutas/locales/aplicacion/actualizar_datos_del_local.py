"""Caso de uso del admin: reemplazar los datos editables de su local."""

from datetime import datetime

from minutas.compartido.dominio.local_id import LocalId
from minutas.locales.aplicacion.panel_del_local import PanelDelLocal
from minutas.locales.aplicacion.version_del_local import VersionDelLocal
from minutas.locales.aplicacion.vista_del_panel import VistaDelPanel
from minutas.locales.dominio.datos_del_local import DatosDelLocal


class ActualizarDatosDelLocal:
    def __init__(self, panel: PanelDelLocal) -> None:
        self._panel = panel

    async def ejecutar(
        self, local_id: LocalId, esperada: VersionDelLocal, datos: DatosDelLocal, ahora: datetime
    ) -> VistaDelPanel:
        return await self._panel.modificar(
            local_id, esperada, ahora, lambda local: local.actualizar_datos(datos)
        )
