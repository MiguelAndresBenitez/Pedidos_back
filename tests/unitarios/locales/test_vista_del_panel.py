from datetime import UTC, date, datetime, time

from minutas.locales.aplicacion.version_del_local import VersionDelLocal
from minutas.locales.aplicacion.vista_del_panel import (
    CambioPendiente,
    PanelDisponible,
    VistaDelPanel,
    crear_vista_del_panel,
)
from minutas.locales.dominio.local import Local, crear_local
from minutas.locales.dominio.modalidad import Modalidad
from minutas.locales.dominio.slug import Slug
from minutas.locales.dominio.whatsapp import Whatsapp
from minutas.locales.dominio.zona_horaria import ZonaHoraria

# Viernes 6/11/2026 a las 21:00 en Buenos Aires.
AHORA = datetime(2026, 11, 7, 0, 0, tzinfo=UTC)


def local() -> Local:
    return crear_local(
        Slug("la-esquina"), "La Esquina", Whatsapp("5493515123456"), frozenset(Modalidad)
    )


def vista(de: Local, ahora: datetime = AHORA) -> PanelDisponible:
    creada: VistaDelPanel = crear_vista_del_panel(de, VersionDelLocal(4), ahora, str)
    assert isinstance(creada, PanelDisponible)
    return creada


def test_crear_vista_sin_cambios_ni_cierre() -> None:
    panel = vista(local())

    assert panel.version == VersionDelLocal(4)
    assert panel.zona_horaria == "America/Argentina/Buenos_Aires"
    assert panel.hora_de_corte == time(6)
    assert panel.cambio_pendiente is None
    assert panel.cierre_manual is None
    assert panel.logo_url is None
    assert panel.abierto_ahora is False
    assert panel.proxima_apertura is None


def test_crear_vista_muestra_el_cambio_de_zona_pendiente() -> None:
    con_cambio = local()
    con_cambio.cambiar_zona_horaria(ZonaHoraria("America/Santiago"), AHORA)

    panel = vista(con_cambio)

    assert panel.zona_horaria == "America/Argentina/Buenos_Aires"
    assert panel.cambio_pendiente == CambioPendiente(
        zona_horaria="America/Santiago", hora_de_corte=time(6), desde_jornada=date(2026, 11, 7)
    )


def test_crear_vista_no_muestra_como_pendiente_un_cambio_que_ya_rige() -> None:
    con_cambio = local()
    con_cambio.cambiar_zona_horaria(ZonaHoraria("America/Santiago"), AHORA)

    panel = vista(con_cambio, datetime(2026, 11, 8, 12, 0, tzinfo=UTC))

    assert panel.zona_horaria == "America/Santiago"
    assert panel.cambio_pendiente is None
