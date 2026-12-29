"""Rutas del panel del admin: el local sale de la sesión, nunca de un parámetro del cliente.

La dependencia de la sesión se aplica a todo el router: ninguna ruta del panel la puede
olvidar. Toda escritura exige `If-Match` y responde la vista completa con el `ETag` nuevo.
"""

from datetime import datetime

from fastapi import APIRouter, Depends, Request, Response

from minutas.api.dependencias import (
    AhoraInyectado,
    CasosInyectados,
    SesionInyectada,
    obtener_sesion_del_panel,
    sin_cache,
)
from minutas.api.esquemas_del_panel import (
    CierreManualHttp,
    DatosHttp,
    HoraDeCorteHttp,
    HorariosHttp,
    PanelHttp,
    PanelSuspendidoHttp,
    crear_panel_http,
)
from minutas.api.lectura_de_archivo import leer_archivo_del_formulario
from minutas.api.version_http import VersionEsperada, poner_etag
from minutas.composicion import CasosDeUso
from minutas.identidad.aplicacion.sesion_del_panel import SesionDelPanel
from minutas.locales.aplicacion.version_del_local import VersionDelLocal
from minutas.locales.aplicacion.vista_del_panel import VistaDelPanel
from minutas.locales.dominio.imagen import TAMANIO_MAXIMO_DE_IMAGEN, TipoDeImagen

PREFIJO_DEL_PANEL = "/api/v1/panel"

router_del_panel = APIRouter(
    prefix=PREFIJO_DEL_PANEL,
    tags=["panel"],
    dependencies=[Depends(obtener_sesion_del_panel), Depends(sin_cache)],
)

type PanelRespondido = PanelHttp | PanelSuspendidoHttp


def responder(vista: VistaDelPanel, response: Response) -> PanelRespondido:
    poner_etag(response, vista.version)
    return crear_panel_http(vista)


@router_del_panel.get("/local")
async def obtener_local(
    sesion: SesionInyectada, casos: CasosInyectados, ahora: AhoraInyectado, response: Response
) -> PanelRespondido:
    vista = await casos.obtener_local_del_panel.ejecutar(sesion.local_id, ahora)
    return responder(vista, response)


@router_del_panel.put("/local/datos")
async def actualizar_datos(
    cuerpo: DatosHttp,
    sesion: SesionInyectada,
    esperada: VersionEsperada,
    casos: CasosInyectados,
    ahora: AhoraInyectado,
    response: Response,
) -> PanelRespondido:
    vista = await casos.actualizar_datos_del_local.ejecutar(
        sesion.local_id, esperada, cuerpo.a_dominio(), ahora
    )
    return responder(vista, response)


@router_del_panel.put("/local/hora-de-corte")
async def cambiar_hora_de_corte(
    cuerpo: HoraDeCorteHttp,
    sesion: SesionInyectada,
    esperada: VersionEsperada,
    casos: CasosInyectados,
    ahora: AhoraInyectado,
    response: Response,
) -> PanelRespondido:
    vista = await casos.cambiar_hora_de_corte.ejecutar(
        sesion.local_id, esperada, cuerpo.hora_de_corte, ahora
    )
    return responder(vista, response)


@router_del_panel.put("/local/horarios")
async def reemplazar_horario(
    cuerpo: HorariosHttp,
    sesion: SesionInyectada,
    esperada: VersionEsperada,
    casos: CasosInyectados,
    ahora: AhoraInyectado,
    response: Response,
) -> PanelRespondido:
    vista = await casos.reemplazar_horario.ejecutar(
        sesion.local_id, esperada, cuerpo.a_dominio(), ahora
    )
    return responder(vista, response)


@router_del_panel.put("/local/cierre-manual")
async def cerrar_manualmente(
    cuerpo: CierreManualHttp,
    sesion: SesionInyectada,
    esperada: VersionEsperada,
    casos: CasosInyectados,
    ahora: AhoraInyectado,
    response: Response,
) -> PanelRespondido:
    vista = await casos.cerrar_manualmente.ejecutar(sesion.local_id, esperada, cuerpo.tipo, ahora)
    return responder(vista, response)


@router_del_panel.delete("/local/cierre-manual")
async def reabrir(
    sesion: SesionInyectada,
    esperada: VersionEsperada,
    casos: CasosInyectados,
    ahora: AhoraInyectado,
    response: Response,
) -> PanelRespondido:
    vista = await casos.reabrir.ejecutar(sesion.local_id, esperada, ahora)
    return responder(vista, response)


async def subir_imagen(
    tipo: TipoDeImagen,
    request: Request,
    sesion: SesionDelPanel,
    esperada: VersionDelLocal,
    casos: CasosDeUso,
    ahora: datetime,
) -> VistaDelPanel:
    """La sesión y el formato de `If-Match` ya están validados (son dependencias). El caso de
    uso compara la versión y la suspensión, y recién después lee el cuerpo."""

    async def leer() -> bytes:
        return await leer_archivo_del_formulario(request, "archivo", TAMANIO_MAXIMO_DE_IMAGEN)

    return await casos.subir_imagen_del_local.ejecutar(sesion.local_id, esperada, tipo, leer, ahora)


@router_del_panel.post("/local/logo")
async def subir_logo(
    request: Request,
    sesion: SesionInyectada,
    esperada: VersionEsperada,
    casos: CasosInyectados,
    ahora: AhoraInyectado,
    response: Response,
) -> PanelRespondido:
    vista = await subir_imagen(TipoDeImagen.LOGO, request, sesion, esperada, casos, ahora)
    return responder(vista, response)


@router_del_panel.post("/local/portada")
async def subir_portada(
    request: Request,
    sesion: SesionInyectada,
    esperada: VersionEsperada,
    casos: CasosInyectados,
    ahora: AhoraInyectado,
    response: Response,
) -> PanelRespondido:
    vista = await subir_imagen(TipoDeImagen.PORTADA, request, sesion, esperada, casos, ahora)
    return responder(vista, response)
