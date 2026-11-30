"""Servicios de la app armados con dobles en memoria, para la API y la consola sin base."""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from minutas.composicion import Servicios
from minutas.identidad.dominio.sesion import PoliticaDeSesiones
from soporte.identidad_en_memoria import (
    BaseDeIdentidadEnMemoria,
    GeneradorDeTokensFijo,
    VerificadorFalso,
)
from soporte.imagenes_en_memoria import (
    AlmacenDeImagenesEnMemoria,
    LectorSinImagenes,
    ProcesadorDeImagenesFalso,
)
from soporte.locales_en_memoria import BaseDeLocalesEnMemoria
from soporte.reloj_fijo import RelojFijo

# Viernes 6/11/2026 a las 21:00 en Buenos Aires.
INSTANTE_DE_PRUEBA = datetime(2026, 11, 7, 0, 0, tzinfo=UTC)
POLITICA_DE_PRUEBA = PoliticaDeSesiones(
    inactividad_maxima=timedelta(days=7), duracion_maxima=timedelta(days=30)
)


@dataclass
class ServiciosEnMemoria:
    locales: BaseDeLocalesEnMemoria
    reloj: RelojFijo
    almacen: AlmacenDeImagenesEnMemoria
    identidad: BaseDeIdentidadEnMemoria
    verificador: VerificadorFalso
    servicios: Servicios


async def no_cerrar_nada() -> None:
    return None


def crear_servicios_en_memoria() -> ServiciosEnMemoria:
    locales = BaseDeLocalesEnMemoria()
    reloj = RelojFijo(INSTANTE_DE_PRUEBA)
    almacen = AlmacenDeImagenesEnMemoria()
    identidad = BaseDeIdentidadEnMemoria()
    verificador = VerificadorFalso()
    servicios = Servicios(
        crear_unidad_del_local=locales.crear_unidad_del_local,
        crear_unidad_del_directorio=locales.crear_unidad_del_directorio,
        reloj=reloj,
        procesador_de_imagenes=ProcesadorDeImagenesFalso(),
        almacen_de_imagenes=almacen,
        lector_de_imagenes=LectorSinImagenes(),
        crear_unidad_de_identidad=identidad.crear_unidad,
        crear_unidad_del_alta_de_admin=identidad.crear_unidad_del_alta,
        verificador_de_identidad=verificador,
        generador_de_tokens=GeneradorDeTokensFijo(),
        politica_de_sesiones=POLITICA_DE_PRUEBA,
        cerrar=no_cerrar_nada,
    )
    return ServiciosEnMemoria(locales, reloj, almacen, identidad, verificador, servicios)
