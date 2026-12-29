"""Caso de uso del admin: reemplazar las franjas de toda la semana."""

from datetime import datetime

from minutas.compartido.dominio.local_id import LocalId
from minutas.locales.aplicacion.panel_del_local import PanelDelLocal
from minutas.locales.aplicacion.version_del_local import VersionDelLocal
from minutas.locales.aplicacion.vista_del_panel import VistaDelPanel
from minutas.locales.dominio.horario import Horario


class ReemplazarHorario:
    def __init__(self, panel: PanelDelLocal) -> None:
        self._panel = panel

    async def ejecutar(
        self, local_id: LocalId, esperada: VersionDelLocal, horario: Horario, ahora: datetime
    ) -> VistaDelPanel:
        return await self._panel.modificar(
            local_id, esperada, ahora, lambda local: local.reemplazar_horario(horario, ahora)
        )
