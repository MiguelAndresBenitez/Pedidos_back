"""Esquemas HTTP del panel: traducen la vista de la aplicación y arman los valores del dominio."""

from datetime import date, datetime
from typing import Literal, assert_never

from pydantic import BaseModel

from minutas.api.esquemas_comunes import FranjaHttp, Hora
from minutas.locales.aplicacion.tipo_de_cierre import TipoDeCierre
from minutas.locales.aplicacion.vista_del_panel import (
    CambioPendiente,
    CierreDelPanel,
    PanelDisponible,
    PanelSuspendido,
    VistaDelPanel,
)
from minutas.locales.dominio.color import Color
from minutas.locales.dominio.datos_del_local import DatosDelLocal
from minutas.locales.dominio.franja_horaria import FranjaHoraria
from minutas.locales.dominio.horario import Horario
from minutas.locales.dominio.modalidad import Modalidad
from minutas.locales.dominio.whatsapp import Whatsapp


class CambioPendienteHttp(BaseModel):
    zona_horaria: str
    hora_de_corte: Hora
    desde_jornada: date

    @classmethod
    def desde(cls, cambio: CambioPendiente | None) -> "CambioPendienteHttp | None":
        if cambio is None:
            return None
        return cls(
            zona_horaria=cambio.zona_horaria,
            hora_de_corte=cambio.hora_de_corte,
            desde_jornada=cambio.desde_jornada,
        )


class CierreHttp(BaseModel):
    tipo: TipoDeCierre
    jornada: date | None

    @classmethod
    def desde(cls, cierre: CierreDelPanel | None) -> "CierreHttp | None":
        return None if cierre is None else cls(tipo=cierre.tipo, jornada=cierre.jornada)


class PanelHttp(BaseModel):
    estado: Literal["activo"] = "activo"
    slug: str
    nombre: str
    descripcion: str | None
    direccion: str | None
    whatsapp: str
    color: str
    modalidades: list[Modalidad]
    zona_horaria: str
    hora_de_corte: Hora
    cambio_pendiente: CambioPendienteHttp | None
    horarios: list[FranjaHttp]
    cierre_manual: CierreHttp | None
    logo_url: str | None
    portada_url: str | None
    abierto_ahora: bool
    proxima_apertura: datetime | None


class PanelSuspendidoHttp(BaseModel):
    """Lo justo para el aviso."""

    estado: Literal["suspendido"] = "suspendido"
    slug: str
    nombre: str


def crear_panel_http(vista: VistaDelPanel) -> PanelHttp | PanelSuspendidoHttp:
    match vista:
        case PanelDisponible():
            return PanelHttp(
                slug=vista.slug,
                nombre=vista.nombre,
                descripcion=vista.descripcion,
                direccion=vista.direccion,
                whatsapp=vista.whatsapp,
                color=vista.color,
                modalidades=list(vista.modalidades),
                zona_horaria=vista.zona_horaria,
                hora_de_corte=vista.hora_de_corte,
                cambio_pendiente=CambioPendienteHttp.desde(vista.cambio_pendiente),
                horarios=[FranjaHttp.desde_dominio(franja) for franja in vista.franjas],
                cierre_manual=CierreHttp.desde(vista.cierre_manual),
                logo_url=vista.logo_url,
                portada_url=vista.portada_url,
                abierto_ahora=vista.abierto_ahora,
                proxima_apertura=vista.proxima_apertura,
            )
        case PanelSuspendido():
            return PanelSuspendidoHttp(slug=vista.slug, nombre=vista.nombre)
        case _:
            assert_never(vista)


class DatosHttp(BaseModel):
    """El formulario entero: todos los campos presentes; descripción y dirección admiten null."""

    nombre: str
    descripcion: str | None
    direccion: str | None
    whatsapp: str
    color: str
    modalidades: list[Modalidad]

    def a_dominio(self) -> DatosDelLocal:
        return DatosDelLocal(
            nombre=self.nombre,
            descripcion=self.descripcion,
            direccion=self.direccion,
            whatsapp=Whatsapp.desde_texto(self.whatsapp),
            color=Color.desde_texto(self.color),
            modalidades=frozenset(self.modalidades),
        )


class HoraDeCorteHttp(BaseModel):
    hora_de_corte: Hora


class HorariosHttp(BaseModel):
    franjas: list[FranjaHttp]

    def a_dominio(self) -> Horario:
        return Horario(
            tuple(
                FranjaHoraria(franja.dia.a_dominio(), franja.apertura, franja.cierre)
                for franja in self.franjas
            )
        )


class CierreManualHttp(BaseModel):
    tipo: TipoDeCierre
