"""Dependencias de FastAPI: casos de uso, la hora, el lector de imágenes y la sesión del panel.

Las rutas no reciben `Servicios` entero: piden solo lo que usan.
"""

from datetime import datetime
from typing import Annotated, cast

from fastapi import Depends, Request, Response

from minutas.api.cookies import COOKIE_DE_SESION, leer_cookie
from minutas.composicion import CasosDeUso, Servicios
from minutas.identidad.aplicacion.sesion_del_panel import SesionDelPanel
from minutas.identidad.dominio.errores import SesionRequerida
from minutas.locales.aplicacion.lector_de_imagenes import LectorDeImagenes


def obtener_servicios(request: Request) -> Servicios:
    return cast(Servicios, request.app.state.servicios)


def obtener_casos_de_uso(request: Request) -> CasosDeUso:
    return cast(CasosDeUso, request.app.state.casos_de_uso)


ServiciosInyectados = Annotated[Servicios, Depends(obtener_servicios)]
CasosInyectados = Annotated[CasosDeUso, Depends(obtener_casos_de_uso)]


def obtener_ahora(servicios: ServiciosInyectados) -> datetime:
    """Un solo instante por solicitud: FastAPI resuelve cada dependencia una vez por request."""
    return servicios.reloj.ahora()


AhoraInyectado = Annotated[datetime, Depends(obtener_ahora)]


def obtener_lector_de_imagenes(servicios: ServiciosInyectados) -> LectorDeImagenes:
    return servicios.lector_de_imagenes


LectorInyectado = Annotated[LectorDeImagenes, Depends(obtener_lector_de_imagenes)]


async def obtener_sesion_del_panel(
    request: Request, casos: CasosInyectados, ahora: AhoraInyectado
) -> SesionDelPanel:
    """Sin cookie, o con una sesión desconocida o vencida: 401 `sesion_requerida`."""
    token = leer_cookie(request, COOKIE_DE_SESION)
    if token is None:
        raise SesionRequerida()
    return await casos.obtener_sesion_vigente.ejecutar(token, ahora)


SesionInyectada = Annotated[SesionDelPanel, Depends(obtener_sesion_del_panel)]


def sin_cache(response: Response) -> None:
    """Las respuestas con datos de la sesión no se guardan en ninguna caché."""
    response.headers["Cache-Control"] = "no-store"
