"""Los dos cierres que elige el admin, como los nombra el panel."""

from enum import StrEnum


class TipoDeCierre(StrEnum):
    POR_HOY = "por_hoy"
    HASTA_NUEVO_AVISO = "hasta_nuevo_aviso"
