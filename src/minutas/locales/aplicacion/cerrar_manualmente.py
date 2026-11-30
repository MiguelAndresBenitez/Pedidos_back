"""Caso de uso del admin: cerrar el local por hoy o hasta nuevo aviso."""

from collections.abc import Callable
from datetime import datetime

from minutas.compartido.dominio.local_id import LocalId
from minutas.locales.aplicacion.panel_del_local import PanelDelLocal
from minutas.locales.aplicacion.tipo_de_cierre import TipoDeCierre
from minutas.locales.aplicacion.version_del_local import VersionDelLocal
from minutas.locales.aplicacion.vista_del_panel import VistaDelPanel
from minutas.locales.dominio.local import Local


def _cerrar_por_hoy(local: Local, ahora: datetime) -> None:
    local.cerrar_por_hoy(ahora)


def _cerrar_hasta_nuevo_aviso(local: Local, _ahora: datetime) -> None:
    local.cerrar_hasta_nuevo_aviso()


CIERRES_POR_TIPO: dict[TipoDeCierre, Callable[[Local, datetime], None]] = {
    TipoDeCierre.POR_HOY: _cerrar_por_hoy,
    TipoDeCierre.HASTA_NUEVO_AVISO: _cerrar_hasta_nuevo_aviso,
}


class CerrarManualmente:
    def __init__(self, panel: PanelDelLocal) -> None:
        self._panel = panel

    async def ejecutar(
        self, local_id: LocalId, esperada: VersionDelLocal, tipo: TipoDeCierre, ahora: datetime
    ) -> VistaDelPanel:
        return await self._panel.modificar(
            local_id, esperada, ahora, lambda local: CIERRES_POR_TIPO[tipo](local, ahora)
        )
