"""Rutas de autenticación: nonce, login con Google, la sesión actual y logout."""

import ipaddress
from http import HTTPStatus

from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import JSONResponse

from minutas.api.cookies import (
    COOKIE_DE_SESION,
    COOKIE_DEL_NONCE,
    DURACION_DEL_NONCE,
    borrar_cookie,
    leer_cookie,
    poner_cookie,
)
from minutas.api.dependencias import AhoraInyectado, CasosInyectados, SesionInyectada, sin_cache
from minutas.api.errores_http import crear_respuesta_de_error
from minutas.api.esquemas_de_auth import CredencialHttp, NonceHttp, UsuarioDeLaSesionHttp

router_de_auth = APIRouter(prefix="/api/v1/auth", tags=["auth"], dependencies=[Depends(sin_cache)])


@router_de_auth.post("/nonce")
async def crear_nonce(response: Response, casos: CasosInyectados) -> NonceHttp:
    nonce = casos.crear_nonce_de_login.ejecutar()
    poner_cookie(response, COOKIE_DEL_NONCE, nonce.secreto, DURACION_DEL_NONCE)
    return NonceHttp(nonce=nonce.nonce)


@router_de_auth.post("/google", response_model=UsuarioDeLaSesionHttp)
async def iniciar_sesion_con_google(
    cuerpo: CredencialHttp,
    request: Request,
    response: Response,
    casos: CasosInyectados,
    ahora: AhoraInyectado,
) -> UsuarioDeLaSesionHttp | JSONResponse:
    """Salga bien o mal, incluso con un error inesperado, la respuesta borra la cookie del nonce.

    El servidor no recuerda los nonces: borrar la cookie hace que el navegador no lo reuse,
    pero no impide reintentar a quien guarde la cookie y la credencial dentro de los 15 minutos.
    """
    try:
        inicio = await casos.iniciar_sesion_con_google.ejecutar(
            cuerpo.credencial,
            leer_cookie(request, COOKIE_DEL_NONCE),
            ahora,
            ip=ip_del_cliente(request),
            user_agent=request.headers.get("user-agent"),
            token_anterior=leer_cookie(request, COOKIE_DE_SESION),
        )
    except Exception as error:
        problema = crear_respuesta_de_error(error)
        borrar_cookie(problema, COOKIE_DEL_NONCE)
        problema.headers["Cache-Control"] = "no-store"
        return problema
    borrar_cookie(response, COOKIE_DEL_NONCE)
    poner_cookie(response, COOKIE_DE_SESION, inicio.token, inicio.expira_en - ahora)
    return UsuarioDeLaSesionHttp.desde_sesion(inicio.sesion)


@router_de_auth.get("/me")
async def obtener_usuario_de_la_sesion(sesion: SesionInyectada) -> UsuarioDeLaSesionHttp:
    return UsuarioDeLaSesionHttp.desde_sesion(sesion)


@router_de_auth.post("/logout", status_code=HTTPStatus.NO_CONTENT)
async def cerrar_sesion(request: Request, response: Response, casos: CasosInyectados) -> None:
    """Idempotente: sin cookie, o con una sesión que ya no existe, también responde 204."""
    token = leer_cookie(request, COOKIE_DE_SESION)
    if token is not None:
        await casos.cerrar_sesion.ejecutar(token)
    borrar_cookie(response, COOKIE_DE_SESION)


def ip_del_cliente(request: Request) -> str | None:
    """La columna es `inet`: lo que no sea una IP (un cliente de prueba) se guarda nulo."""
    host = request.client.host if request.client else ""
    try:
        return str(ipaddress.ip_address(host))
    except ValueError:
        return None
