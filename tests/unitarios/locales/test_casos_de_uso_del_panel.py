from collections.abc import Awaitable, Callable
from dataclasses import replace
from datetime import UTC, date, datetime, time

import pytest

from minutas.locales.aplicacion.actualizar_datos_del_local import ActualizarDatosDelLocal
from minutas.locales.aplicacion.cambiar_hora_de_corte import CambiarHoraDeCorte
from minutas.locales.aplicacion.cerrar_manualmente import CerrarManualmente
from minutas.locales.aplicacion.dar_de_alta_local import DarDeAltaLocal
from minutas.locales.aplicacion.obtener_local_del_panel import ObtenerLocalDelPanel
from minutas.locales.aplicacion.panel_del_local import PanelDelLocal
from minutas.locales.aplicacion.reabrir import Reabrir
from minutas.locales.aplicacion.reemplazar_horario import ReemplazarHorario
from minutas.locales.aplicacion.subir_imagen_del_local import SubirImagenDelLocal
from minutas.locales.aplicacion.tipo_de_cierre import TipoDeCierre
from minutas.locales.aplicacion.version_del_local import VersionDelLocal
from minutas.locales.aplicacion.vista_del_panel import (
    CambioPendiente,
    CierreDelPanel,
    PanelDisponible,
    PanelSuspendido,
    VistaDelPanel,
)
from minutas.locales.dominio.cierre_manual import SinCierre
from minutas.locales.dominio.dia_de_la_semana import DiaDeLaSemana
from minutas.locales.dominio.errores import (
    FranjaCortaLaHoraDeCorte,
    LocalModificadoEnParalelo,
    LocalSuspendido,
)
from minutas.locales.dominio.franja_horaria import FranjaHoraria
from minutas.locales.dominio.horario import Horario
from minutas.locales.dominio.imagen import TipoDeImagen
from minutas.locales.dominio.local import Local
from minutas.locales.dominio.modalidad import Modalidad
from minutas.locales.dominio.slug import Slug
from minutas.locales.dominio.whatsapp import Whatsapp
from soporte.imagenes_en_memoria import AlmacenDeImagenesEnMemoria, ProcesadorDeImagenesFalso
from soporte.locales_en_memoria import BaseDeLocalesEnMemoria

# Viernes 6/11/2026 a las 21:00 en Buenos Aires.
AHORA = datetime(2026, 11, 7, 0, 0, tzinfo=UTC)
V0 = VersionDelLocal(0)


@pytest.fixture
def base() -> BaseDeLocalesEnMemoria:
    return BaseDeLocalesEnMemoria()


@pytest.fixture
def almacen() -> AlmacenDeImagenesEnMemoria:
    return AlmacenDeImagenesEnMemoria()


@pytest.fixture
def panel(base: BaseDeLocalesEnMemoria, almacen: AlmacenDeImagenesEnMemoria) -> PanelDelLocal:
    return PanelDelLocal(base.crear_unidad_del_local, almacen)


@pytest.fixture
async def local(base: BaseDeLocalesEnMemoria) -> Local:
    return await DarDeAltaLocal(base.crear_unidad_del_local).ejecutar(
        Slug("la-esquina"), "La Esquina", Whatsapp("5493515123456"), frozenset({Modalidad.RETIRO})
    )


def disponible(vista: VistaDelPanel) -> PanelDisponible:
    assert isinstance(vista, PanelDisponible)
    return vista


async def test_actualizar_datos_guarda_y_devuelve_la_vista_con_la_version_nueva(
    base: BaseDeLocalesEnMemoria, panel: PanelDelLocal, local: Local
) -> None:
    datos = replace(local.datos, nombre="La Esquina de Ana")

    vista = await ActualizarDatosDelLocal(panel).ejecutar(local.id, V0, datos, AHORA)

    assert disponible(vista).nombre == "La Esquina de Ana"
    assert vista.version == VersionDelLocal(1)
    assert base.locales[local.id].datos == datos


async def test_modificar_con_una_version_vieja_no_guarda_nada(
    base: BaseDeLocalesEnMemoria, panel: PanelDelLocal, local: Local
) -> None:
    datos = replace(local.datos, nombre="Pisado")
    await ActualizarDatosDelLocal(panel).ejecutar(local.id, V0, local.datos, AHORA)

    with pytest.raises(LocalModificadoEnParalelo):
        await ActualizarDatosDelLocal(panel).ejecutar(local.id, V0, datos, AHORA)
    assert base.locales[local.id].datos.nombre == "La Esquina"


async def test_reemplazar_horario_invalido_no_guarda_nada(
    base: BaseDeLocalesEnMemoria, panel: PanelDelLocal, local: Local
) -> None:
    horario = Horario((FranjaHoraria(DiaDeLaSemana.LUNES, time(20), time(9)),))

    with pytest.raises(FranjaCortaLaHoraDeCorte):
        await ReemplazarHorario(panel).ejecutar(local.id, V0, horario, AHORA)

    assert base.locales[local.id].horario == Horario.vacio()


async def test_cambiar_hora_de_corte_se_ve_como_cambio_pendiente(
    panel: PanelDelLocal, local: Local
) -> None:
    vista = disponible(await CambiarHoraDeCorte(panel).ejecutar(local.id, V0, time(5), AHORA))

    assert vista.hora_de_corte == time(6)
    assert vista.cambio_pendiente == CambioPendiente(
        zona_horaria="America/Argentina/Buenos_Aires",
        hora_de_corte=time(5),
        desde_jornada=date(2026, 11, 7),
    )


@pytest.mark.parametrize(
    ("tipo", "jornada"),
    [(TipoDeCierre.POR_HOY, date(2026, 11, 6)), (TipoDeCierre.HASTA_NUEVO_AVISO, None)],
)
async def test_cerrar_manualmente_y_reabrir(
    base: BaseDeLocalesEnMemoria,
    panel: PanelDelLocal,
    local: Local,
    tipo: TipoDeCierre,
    jornada: date | None,
) -> None:
    cerrado = disponible(await CerrarManualmente(panel).ejecutar(local.id, V0, tipo, AHORA))
    assert cerrado.cierre_manual == CierreDelPanel(tipo=tipo, jornada=jornada)

    reabierto = disponible(await Reabrir(panel).ejecutar(local.id, cerrado.version, AHORA))
    assert reabierto.cierre_manual is None
    assert base.locales[local.id].cierre_manual == SinCierre()


async def test_subir_imagen_la_procesa_con_las_medidas_del_tipo_y_la_guarda(
    panel: PanelDelLocal, almacen: AlmacenDeImagenesEnMemoria, local: Local
) -> None:
    subir = SubirImagenDelLocal(panel, ProcesadorDeImagenesFalso(), almacen)

    vista = disponible(await subir.ejecutar(local.id, V0, TipoDeImagen.LOGO, leer(b"foto"), AHORA))

    [(nombre, contenido)] = almacen.imagenes.items()
    assert contenido == b"webp 512x512:foto"
    assert vista.logo_url == almacen.obtener_url_publica(nombre)


def leer(contenido: bytes) -> Callable[[], Awaitable[bytes]]:
    async def lector() -> bytes:
        return contenido

    return lector


async def sin_leer() -> bytes:
    raise AssertionError("Con el local suspendido no se lee la imagen")


class ProcesadorQueNoDebeUsarse:
    async def procesar(self, contenido: bytes, medidas_maximas: object) -> bytes:
        raise AssertionError("Con el local suspendido no se procesa la imagen")


async def test_subir_imagen_a_un_local_suspendido_falla_antes_de_leerla_y_procesarla(
    base: BaseDeLocalesEnMemoria,
    panel: PanelDelLocal,
    almacen: AlmacenDeImagenesEnMemoria,
    local: Local,
) -> None:
    base.locales[local.id].suspender()
    subir = SubirImagenDelLocal(panel, ProcesadorQueNoDebeUsarse(), almacen)

    with pytest.raises(LocalSuspendido):
        await subir.ejecutar(local.id, V0, TipoDeImagen.PORTADA, sin_leer, AHORA)

    assert almacen.imagenes == {}


async def test_obtener_local_del_panel_suspendido_devuelve_solo_el_aviso(
    base: BaseDeLocalesEnMemoria, panel: PanelDelLocal, local: Local
) -> None:
    base.locales[local.id].suspender()

    vista = await ObtenerLocalDelPanel(panel).ejecutar(local.id, AHORA)

    assert vista == PanelSuspendido(version=V0, slug="la-esquina", nombre="La Esquina")
