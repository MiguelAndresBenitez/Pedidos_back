"""Protección CSRF: toda escritura tiene que venir de un origen permitido.

`Origin` ausente o `null` se rechaza, y la comparación es exacta (esquema, host y puerto),
sin prefijos ni comodines. Cubre también el login, para que otro sitio no pueda loguear al
navegador con una cuenta ajena. Ningún `GET` modifica datos, así que no se controla.
"""

from http import HTTPStatus

from starlette.datastructures import Headers
from starlette.types import ASGIApp, Receive, Scope, Send

from minutas.api.errores_http import crear_problema

METODOS_DE_ESCRITURA = frozenset({"POST", "PUT", "PATCH", "DELETE"})
CODIGO_DE_ORIGEN_NO_PERMITIDO = "origen_no_permitido"


class MiddlewareDeOrigen:
    def __init__(self, app: ASGIApp, origenes_permitidos: frozenset[str]) -> None:
        self._app = app
        self._origenes_permitidos = origenes_permitidos

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and not self._permite(scope):
            respuesta = crear_problema(
                HTTPStatus.FORBIDDEN,
                CODIGO_DE_ORIGEN_NO_PERMITIDO,
                "La solicitud no viene de un origen permitido",
            )
            await respuesta(scope, receive, send)
            return
        await self._app(scope, receive, send)

    def _permite(self, scope: Scope) -> bool:
        origen = Headers(scope=scope).get("origin")
        return scope["method"] not in METODOS_DE_ESCRITURA or origen in self._origenes_permitidos
