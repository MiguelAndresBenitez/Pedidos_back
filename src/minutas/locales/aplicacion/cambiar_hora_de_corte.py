"""Caso de uso del admin: cambiar la hora de corte. Rige desde la próxima jornada."""

from datetime import datetime, time

from minutas.compartido.dominio.local_id import LocalId
from minutas.locales.aplicacion.panel_del_local import PanelDelLocal
from minutas.locales.aplicacion.version_del_local import VersionDelLocal
from minutas.locales.aplicacion.vista_del_panel import VistaDelPanel


class CambiarHoraDeCorte:
    def __init__(self, panel: PanelDelLocal) -> None:
        self._panel = panel

    async def ejecutar(
        self, local_id: LocalId, esperada: VersionDelLocal, corte: time, ahora: datetime
    ) -> VistaDelPanel:
        return await self._panel.modificar(
            local_id, esperada, ahora, lambda local: local.cambiar_hora_de_corte(corte, ahora)
        )
