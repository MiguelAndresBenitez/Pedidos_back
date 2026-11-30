"""Raíz de composición compartida por la API y la consola: arma adaptadores y casos de uso."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass

import httpx

from minutas.compartido.aplicacion.reloj import Reloj
from minutas.compartido.dominio.local_id import LocalId
from minutas.compartido.infraestructura.base_de_datos import (
    crear_fabrica_de_sesiones,
    crear_motor,
)
from minutas.compartido.infraestructura.configuracion import Configuracion
from minutas.compartido.infraestructura.reloj_del_sistema import RelojDelSistema
from minutas.identidad.aplicacion.cerrar_sesion import CerrarSesion
from minutas.identidad.aplicacion.crear_nonce_de_login import CrearNonceDeLogin
from minutas.identidad.aplicacion.dar_de_alta_admin import DarDeAltaAdmin
from minutas.identidad.aplicacion.generador_de_tokens import GeneradorDeTokens
from minutas.identidad.aplicacion.iniciar_sesion_con_google import IniciarSesionConGoogle
from minutas.identidad.aplicacion.obtener_sesion_vigente import ObtenerSesionVigente
from minutas.identidad.aplicacion.purgar_sesiones_vencidas import PurgarSesionesVencidas
from minutas.identidad.aplicacion.revocar_sesiones import RevocarSesiones
from minutas.identidad.aplicacion.unidades_de_trabajo import (
    FabricaDeUnidadesDeIdentidad,
    FabricaDeUnidadesDelAltaDeAdmin,
    UnidadDeIdentidad,
    UnidadDelAltaDeAdmin,
)
from minutas.identidad.aplicacion.verificador_de_identidad import VerificadorDeIdentidad
from minutas.identidad.dominio.sesion import PoliticaDeSesiones
from minutas.identidad.infraestructura.generador_de_tokens_seguro import GeneradorDeTokensSeguro
from minutas.identidad.infraestructura.unidades_de_trabajo_sqlalchemy import (
    UnidadDeIdentidadSQLAlchemy,
    UnidadDelAltaDeAdminSQLAlchemy,
)
from minutas.identidad.infraestructura.verificador_de_google import (
    CertificadosDeGoogle,
    VerificadorDeGoogle,
)
from minutas.locales.aplicacion.actualizar_datos_del_local import ActualizarDatosDelLocal
from minutas.locales.aplicacion.almacen_de_imagenes import AlmacenDeImagenes
from minutas.locales.aplicacion.cambiar_hora_de_corte import CambiarHoraDeCorte
from minutas.locales.aplicacion.cambiar_slug import CambiarSlug
from minutas.locales.aplicacion.cambiar_zona_horaria import CambiarZonaHoraria
from minutas.locales.aplicacion.cerrar_manualmente import CerrarManualmente
from minutas.locales.aplicacion.dar_de_alta_local import DarDeAltaLocal
from minutas.locales.aplicacion.lector_de_imagenes import LectorDeImagenes
from minutas.locales.aplicacion.locales_por_slug import LocalesPorSlug
from minutas.locales.aplicacion.obtener_local_del_panel import ObtenerLocalDelPanel
from minutas.locales.aplicacion.obtener_tienda import ObtenerTienda
from minutas.locales.aplicacion.panel_del_local import PanelDelLocal
from minutas.locales.aplicacion.procesador_de_imagenes import ProcesadorDeImagenes
from minutas.locales.aplicacion.reabrir import Reabrir
from minutas.locales.aplicacion.reactivar_local import ReactivarLocal
from minutas.locales.aplicacion.reemplazar_horario import ReemplazarHorario
from minutas.locales.aplicacion.subir_imagen_del_local import SubirImagenDelLocal
from minutas.locales.aplicacion.suspender_local import SuspenderLocal
from minutas.locales.aplicacion.unidades_de_trabajo import (
    FabricaDeUnidadesDelDirectorio,
    FabricaDeUnidadesDelLocal,
    UnidadDeTrabajoDelDirectorio,
    UnidadDeTrabajoDelLocal,
)
from minutas.locales.dominio.errores import LocalNoEncontrado, SlugInvalido
from minutas.locales.dominio.slug import Slug
from minutas.locales.infraestructura.almacen_de_imagenes_en_disco import AlmacenDeImagenesEnDisco
from minutas.locales.infraestructura.procesador_de_imagenes_con_pillow import (
    ProcesadorDeImagenesConPillow,
)
from minutas.locales.infraestructura.unidades_de_trabajo_sqlalchemy import (
    UnidadDelDirectorioSQLAlchemy,
    UnidadDelLocalSQLAlchemy,
)


@dataclass(frozen=True, kw_only=True)
class Servicios:
    """Adaptadores de los casos de uso; los tests los reemplazan por dobles en memoria."""

    crear_unidad_del_local: FabricaDeUnidadesDelLocal
    crear_unidad_del_directorio: FabricaDeUnidadesDelDirectorio
    reloj: Reloj
    procesador_de_imagenes: ProcesadorDeImagenes
    almacen_de_imagenes: AlmacenDeImagenes
    lector_de_imagenes: LectorDeImagenes
    crear_unidad_de_identidad: FabricaDeUnidadesDeIdentidad
    crear_unidad_del_alta_de_admin: FabricaDeUnidadesDelAltaDeAdmin
    verificador_de_identidad: VerificadorDeIdentidad
    generador_de_tokens: GeneradorDeTokens
    politica_de_sesiones: PoliticaDeSesiones
    cerrar: Callable[[], Awaitable[None]]


def crear_servicios(configuracion: Configuracion) -> Servicios:
    motor = crear_motor(configuracion.url_base_de_datos.get_secret_value())
    fabrica = crear_fabrica_de_sesiones(motor)

    def crear_unidad_del_local(local_id: LocalId) -> UnidadDeTrabajoDelLocal:
        return UnidadDelLocalSQLAlchemy(fabrica, local_id)

    def crear_unidad_del_directorio() -> UnidadDeTrabajoDelDirectorio:
        return UnidadDelDirectorioSQLAlchemy(fabrica)

    def crear_unidad_de_identidad() -> UnidadDeIdentidad:
        return UnidadDeIdentidadSQLAlchemy(fabrica)

    def crear_unidad_del_alta_de_admin(local_id: LocalId) -> UnidadDelAltaDeAdmin:
        return UnidadDelAltaDeAdminSQLAlchemy(fabrica, local_id)

    cliente_http = httpx.AsyncClient(timeout=10)

    async def cerrar() -> None:
        await cliente_http.aclose()
        await motor.dispose()

    imagenes = AlmacenDeImagenesEnDisco(
        configuracion.directorio_de_imagenes, configuracion.url_de_imagenes
    )
    return Servicios(
        crear_unidad_del_local=crear_unidad_del_local,
        crear_unidad_del_directorio=crear_unidad_del_directorio,
        reloj=RelojDelSistema(),
        procesador_de_imagenes=ProcesadorDeImagenesConPillow(),
        almacen_de_imagenes=imagenes,
        lector_de_imagenes=imagenes,
        crear_unidad_de_identidad=crear_unidad_de_identidad,
        crear_unidad_del_alta_de_admin=crear_unidad_del_alta_de_admin,
        verificador_de_identidad=VerificadorDeGoogle(
            configuracion.google_client_id, CertificadosDeGoogle(cliente_http)
        ),
        generador_de_tokens=GeneradorDeTokensSeguro(),
        politica_de_sesiones=PoliticaDeSesiones(
            inactividad_maxima=configuracion.sesion_inactividad_maxima,
            duracion_maxima=configuracion.sesion_duracion_maxima,
        ),
        cerrar=cerrar,
    )


class LocalesDeLaPlataformaDesdeLocales:
    """Puente entre contextos: Identidad pregunta por un slug y Locales lo resuelve.

    Vive en la raíz de composición, el único lugar que importa los dos contextos.
    """

    def __init__(self, crear_unidad: FabricaDeUnidadesDelDirectorio) -> None:
        self._crear_unidad = crear_unidad

    async def obtener_local_id_por_slug(self, slug: str) -> LocalId:
        """Un slug mal formado no es de ningún local: `LocalNoEncontrado`, como dice el puerto."""
        try:
            valido = Slug(slug)
        except SlugInvalido as error:
            raise LocalNoEncontrado(f"No hay un local con el slug '{slug}'") from error
        async with self._crear_unidad() as unidad:
            return await unidad.directorio.obtener_local_id_por_slug(valido)


@dataclass(frozen=True, kw_only=True)
class CasosDeUso:
    """Casos de uso ya armados: la API y la consola solo los ejecutan. No tienen estado."""

    dar_de_alta_local: DarDeAltaLocal
    cambiar_slug: CambiarSlug
    cambiar_zona_horaria: CambiarZonaHoraria
    suspender_local: SuspenderLocal
    reactivar_local: ReactivarLocal
    obtener_tienda: ObtenerTienda
    actualizar_datos_del_local: ActualizarDatosDelLocal
    reemplazar_horario: ReemplazarHorario
    cambiar_hora_de_corte: CambiarHoraDeCorte
    cerrar_manualmente: CerrarManualmente
    reabrir: Reabrir
    subir_imagen_del_local: SubirImagenDelLocal
    obtener_local_del_panel: ObtenerLocalDelPanel
    crear_nonce_de_login: CrearNonceDeLogin
    iniciar_sesion_con_google: IniciarSesionConGoogle
    obtener_sesion_vigente: ObtenerSesionVigente
    cerrar_sesion: CerrarSesion
    dar_de_alta_admin: DarDeAltaAdmin
    revocar_sesiones: RevocarSesiones
    purgar_sesiones_vencidas: PurgarSesionesVencidas


def crear_casos_de_uso(servicios: Servicios) -> CasosDeUso:
    del_local = servicios.crear_unidad_del_local
    por_slug = LocalesPorSlug(servicios.crear_unidad_del_directorio, del_local)
    panel = PanelDelLocal(del_local, servicios.almacen_de_imagenes)
    de_identidad = servicios.crear_unidad_de_identidad
    return CasosDeUso(
        dar_de_alta_local=DarDeAltaLocal(del_local),
        cambiar_slug=CambiarSlug(por_slug),
        cambiar_zona_horaria=CambiarZonaHoraria(por_slug),
        suspender_local=SuspenderLocal(por_slug),
        reactivar_local=ReactivarLocal(por_slug),
        obtener_tienda=ObtenerTienda(por_slug, servicios.almacen_de_imagenes),
        actualizar_datos_del_local=ActualizarDatosDelLocal(panel),
        reemplazar_horario=ReemplazarHorario(panel),
        cambiar_hora_de_corte=CambiarHoraDeCorte(panel),
        cerrar_manualmente=CerrarManualmente(panel),
        reabrir=Reabrir(panel),
        subir_imagen_del_local=SubirImagenDelLocal(
            panel, servicios.procesador_de_imagenes, servicios.almacen_de_imagenes
        ),
        obtener_local_del_panel=ObtenerLocalDelPanel(panel),
        crear_nonce_de_login=CrearNonceDeLogin(servicios.generador_de_tokens),
        iniciar_sesion_con_google=IniciarSesionConGoogle(
            servicios.verificador_de_identidad,
            servicios.generador_de_tokens,
            de_identidad,
            servicios.politica_de_sesiones,
        ),
        obtener_sesion_vigente=ObtenerSesionVigente(de_identidad, servicios.politica_de_sesiones),
        cerrar_sesion=CerrarSesion(de_identidad),
        dar_de_alta_admin=DarDeAltaAdmin(
            LocalesDeLaPlataformaDesdeLocales(servicios.crear_unidad_del_directorio),
            servicios.crear_unidad_del_alta_de_admin,
        ),
        revocar_sesiones=RevocarSesiones(de_identidad),
        purgar_sesiones_vencidas=PurgarSesionesVencidas(
            de_identidad, servicios.politica_de_sesiones
        ),
    )
