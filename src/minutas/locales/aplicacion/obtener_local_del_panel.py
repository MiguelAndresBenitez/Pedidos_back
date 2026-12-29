"""Consulta del admin: su local como lo muestra el panel, con la versión para el `ETag`."""

from datetime import datetime

from minutas.compartido.dominio.local_id import LocalId
from minutas.locales.aplicacion.panel_del_local import PanelDelLocal
from minutas.locales.aplicacion.vista_del_panel import VistaDelPanel


class ObtenerLocalDelPanel:
    def __init__(self, panel: PanelDelLocal) -> None:
        self._panel = panel

    async def ejecutar(self, local_id: LocalId, ahora: datetime) -> VistaDelPanel:
        return await self._panel.ver(local_id, ahora)
