"""Las cookies de la autenticación: la sesión y el secreto del nonce del login.

El prefijo `__Host-` obliga a `Secure`, `Path=/` y sin `Domain`: otro sitio no puede
plantarlas. Va siempre, también en desarrollo y en los tests.
"""

from datetime import timedelta
from typing import cast

from fastapi import Request, Response
from fastapi.responses import JSONResponse

from minutas.api.errores_http import crear_problema_de_dominio
from minutas.identidad.dominio.errores import SesionRequerida
from minutas.identidad.dominio.token import Token

COOKIE_DE_SESION = "__Host-sesion"
COOKIE_DEL_NONCE = "__Host-nonce_de_login"
DURACION_DEL_NONCE = timedelta(minutes=15)


def leer_cookie(request: Request, nombre: str) -> Token | None:
    valor = request.cookies.get(nombre)
    return None if valor is None else Token(valor)


def poner_cookie(respuesta: Response, nombre: str, token: Token, duracion: timedelta) -> None:
    respuesta.set_cookie(
        nombre,
        token.valor,
        max_age=int(duracion.total_seconds()),
        path="/",
        secure=True,
        httponly=True,
        samesite="lax",
    )


def borrar_cookie(respuesta: Response, nombre: str) -> None:
    respuesta.delete_cookie(nombre, path="/", secure=True, httponly=True, samesite="lax")


async def manejar_sesion_requerida(_: Request, excepcion: Exception) -> JSONResponse:
    """Una sesión vencida o revocada: 401 y además se borra la cookie, para no mandarla más."""
    respuesta = crear_problema_de_dominio(cast(SesionRequerida, excepcion))
    borrar_cookie(respuesta, COOKIE_DE_SESION)
    respuesta.headers["Cache-Control"] = "no-store"
    return respuesta
