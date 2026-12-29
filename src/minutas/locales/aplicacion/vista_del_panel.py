"""Modelo de lectura del panel: el local como lo ve su admin, ya calculado, con su versión."""

from dataclasses import dataclass
from datetime import date, datetime, time
from typing import assert_never

from minutas.locales.aplicacion.tipo_de_cierre import TipoDeCierre
from minutas.locales.aplicacion.version_del_local import VersionDelLocal
from minutas.locales.aplicacion.vista_de_tienda import UrlDeImagen, url_de_imagen
from minutas.locales.dominio.cierre_manual import (
    CierreHastaNuevoAviso,
    CierreManual,
    CierrePorJornada,
    SinCierre,
)
from minutas.locales.dominio.estado_del_local import Activo, Suspendido
from minutas.locales.dominio.franja_horaria import FranjaHoraria
from minutas.locales.dominio.imagen import TipoDeImagen
from minutas.locales.dominio.jornada import Jornada
from minutas.locales.dominio.local import Local
from minutas.locales.dominio.modalidad import Modalidad


@dataclass(frozen=True, slots=True, kw_only=True)
class CambioPendiente:
    zona_horaria: str
    hora_de_corte: time
    desde_jornada: date


@dataclass(frozen=True, slots=True, kw_only=True)
class CierreDelPanel:
    tipo: TipoDeCierre
    jornada: date | None


@dataclass(frozen=True, slots=True, kw_only=True)
class PanelDisponible:
    version: VersionDelLocal
    slug: str
    nombre: str
    descripcion: str | None
    direccion: str | None
    whatsapp: str
    color: str
    modalidades: tuple[Modalidad, ...]
    zona_horaria: str
    hora_de_corte: time
    cambio_pendiente: CambioPendiente | None
    franjas: tuple[FranjaHoraria, ...]
    cierre_manual: CierreDelPanel | None
    logo_url: str | None
    portada_url: str | None
    abierto_ahora: bool
    proxima_apertura: datetime | None


@dataclass(frozen=True, slots=True, kw_only=True)
class PanelSuspendido:
    """Lo justo para el aviso: el admin entra, pero no puede modificar nada."""

    version: VersionDelLocal
    slug: str
    nombre: str


type VistaDelPanel = PanelDisponible | PanelSuspendido


def cierre_del_panel(cierre: CierreManual) -> CierreDelPanel | None:
    match cierre:
        case SinCierre():
            return None
        case CierrePorJornada(jornada=jornada):
            return CierreDelPanel(tipo=TipoDeCierre.POR_HOY, jornada=jornada)
        case CierreHastaNuevoAviso():
            return CierreDelPanel(tipo=TipoDeCierre.HASTA_NUEVO_AVISO, jornada=None)
        case _:
            assert_never(cierre)


def cambio_pendiente_del_panel(jornada: Jornada) -> CambioPendiente | None:
    pendiente = jornada.cambio_pendiente
    if pendiente is None:
        return None
    reglas, desde = pendiente
    return CambioPendiente(
        zona_horaria=reglas.zona.nombre, hora_de_corte=reglas.corte, desde_jornada=desde
    )


def _disponible(
    local: Local, version: VersionDelLocal, ahora: datetime, url_de: UrlDeImagen
) -> PanelDisponible:
    datos = local.datos
    # Las reglas que rigen ahora: un cambio que ya empezó no se muestra como pendiente.
    jornada = local.jornada.consolidar(ahora)
    return PanelDisponible(
        version=version,
        slug=local.slug.valor,
        nombre=datos.nombre,
        descripcion=datos.descripcion,
        direccion=datos.direccion,
        whatsapp=datos.whatsapp.numero,
        color=datos.color.hexadecimal,
        modalidades=tuple(sorted(datos.modalidades)),
        zona_horaria=jornada.reglas_vigentes.zona.nombre,
        hora_de_corte=jornada.reglas_vigentes.corte,
        cambio_pendiente=cambio_pendiente_del_panel(jornada),
        franjas=local.horario.franjas,
        cierre_manual=cierre_del_panel(local.cierre_manual),
        logo_url=url_de_imagen(local, TipoDeImagen.LOGO, url_de),
        portada_url=url_de_imagen(local, TipoDeImagen.PORTADA, url_de),
        abierto_ahora=local.esta_abierto(ahora),
        proxima_apertura=local.proxima_apertura(ahora),
    )


def crear_vista_del_panel(
    local: Local, version: VersionDelLocal, ahora: datetime, url_de: UrlDeImagen
) -> VistaDelPanel:
    """La variante la decide el estado; el `match` es exhaustivo, como en la tienda."""
    match local.estado:
        case Activo():
            return _disponible(local, version, ahora, url_de)
        case Suspendido():
            return PanelSuspendido(
                version=version, slug=local.slug.valor, nombre=local.datos.nombre
            )
        case _:
            assert_never(local.estado)
