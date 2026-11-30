# Tarea 14: Control de Origin en toda escritura

**Archivos:**
- Crear: `src/minutas/api/middleware_de_origen.py`
- Modificar: `src/minutas/api/app.py`
- Modificar: `tests/api/conftest.py`
- Test: `tests/api/test_origen.py`

---

## Decisiones de diseño

**¿Qué controla?** Toda solicitud `POST`, `PUT`, `PATCH` o `DELETE` tiene que traer un `Origin` igual a uno de `MINUTAS_ORIGENES_PERMITIDOS` (esquema, host y puerto, sin prefijos ni comodines). Ausente o `null` se rechaza con `403 origen_no_permitido`. Cubre también el login, para que otro sitio no pueda loguear al navegador con una cuenta ajena. Ningún `GET` modifica datos.

**¿Por qué un middleware ASGI?** Corre antes de leer el cuerpo y cubre toda ruta, también las que se sumen después. Se registra dentro del middleware de solicitud: el 403 sale en `problem+json` con su `request_id`.

**Tests:** el cliente de la API usa `https://testserver` (httpx no manda una cookie `Secure` por HTTP) y el origen permitido, como el panel. Los casos del control usan `POST /salud`: con el origen permitido pasa y la app responde 405.

---

## Paso 1: Escribir el test que falla

`tests/api/conftest.py` (cambios):

```diff
@@ -33,5 +33,8 @@ def app(configuracion: Configuracion, memoria: ServiciosEnMemoria) -> FastAPI:
 @pytest.fixture
 async def cliente(app: FastAPI) -> AsyncIterator[httpx.AsyncClient]:
     transporte = httpx.ASGITransport(app=app, raise_app_exceptions=False)
-    async with httpx.AsyncClient(transport=transporte, base_url="http://prueba") as cliente:
+    # Como el panel: HTTPS (httpx no manda una cookie `Secure` por HTTP) y el origen permitido.
+    async with httpx.AsyncClient(
+        transport=transporte, base_url="https://testserver", headers={"Origin": ORIGEN}
+    ) as cliente:
         yield cliente
```

`tests/api/test_origen.py`:

```python
from http import HTTPStatus

import httpx
import pytest

from minutas.api.middleware_de_solicitud import CABECERA_ID_DE_SOLICITUD


async def escribir_sin_origen(cliente: httpx.AsyncClient) -> httpx.Response:
    solicitud = cliente.build_request("POST", "/salud")
    del solicitud.headers["Origin"]
    return await cliente.send(solicitud)


async def test_escribir_sin_origen_responde_403_en_problem_json(cliente: httpx.AsyncClient) -> None:
    respuesta = await escribir_sin_origen(cliente)

    assert respuesta.status_code == HTTPStatus.FORBIDDEN
    assert respuesta.headers["content-type"] == "application/problem+json"
    assert respuesta.json()["code"] == "origen_no_permitido"
    assert CABECERA_ID_DE_SOLICITUD in respuesta.headers


@pytest.mark.parametrize(
    "origen",
    ["null", "https://malo.com", "https://morfeed.app:8443", "http://morfeed.app"],
    ids=["null", "otro sitio", "otro puerto", "otro esquema"],
)
async def test_escribir_desde_un_origen_no_permitido_responde_403(
    cliente: httpx.AsyncClient, origen: str
) -> None:
    respuesta = await cliente.post("/salud", headers={"Origin": origen})

    assert respuesta.status_code == HTTPStatus.FORBIDDEN
    assert respuesta.json()["code"] == "origen_no_permitido"


async def test_leer_sin_origen_no_se_controla(cliente: httpx.AsyncClient) -> None:
    solicitud = cliente.build_request("GET", "/salud")
    del solicitud.headers["Origin"]

    assert (await cliente.send(solicitud)).status_code == HTTPStatus.OK


async def test_escribir_desde_el_origen_permitido_llega_a_la_app(
    cliente: httpx.AsyncClient,
) -> None:
    # Pasa el control: `/salud` no acepta POST y la app responde 405.
    assert (await cliente.post("/salud")).status_code == HTTPStatus.METHOD_NOT_ALLOWED
```

## Paso 2: Correr el test y ver que falla

Run: `uv run pytest tests/api/test_origen.py -v`
Expected: FAIL: `assert <HTTPStatus.METHOD_NOT_ALLOWED: 405> == <HTTPStatus.FORBIDDEN: 403>`

## Paso 3: Implementación

`src/minutas/api/app.py` (cambios):

```diff
@@ -7,6 +7,7 @@ from fastapi import FastAPI
 
 from minutas import __version__
 from minutas.api.errores_http import registrar_manejadores_de_errores
+from minutas.api.middleware_de_origen import MiddlewareDeOrigen
 from minutas.api.middleware_de_solicitud import MiddlewareDeSolicitud
 from minutas.api.rutas_de_imagenes import router_de_imagenes
 from minutas.api.rutas_de_tiendas import router_de_tiendas
@@ -28,6 +29,8 @@ def crear_app(configuracion: Configuracion, servicios: Servicios) -> FastAPI:
     app.state.configuracion = configuracion
     app.state.servicios = servicios
     app.state.casos_de_uso = crear_casos_de_uso(servicios)
+    # El último agregado es el más externo: el 403 de origen sale con su `request_id`.
+    app.add_middleware(MiddlewareDeOrigen, origenes_permitidos=configuracion.origenes_permitidos)
     app.add_middleware(MiddlewareDeSolicitud)
     app.include_router(router_de_salud)
     app.include_router(router_de_tiendas)
```

`src/minutas/api/middleware_de_origen.py`:

```python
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
```

## Paso 4: Correr los tests y ver que pasan

Run: `uv run pytest tests/api/test_origen.py -v && uv run ruff check && uv run ruff format --check && uv run mypy && uv run pytest`
Expected: PASS, ruff y mypy limpios, y la suite completa en `425 passed`

## Paso 5: Commit

```bash
git add src/minutas/api/app.py src/minutas/api/middleware_de_origen.py tests/api/conftest.py tests/api/test_origen.py
git commit -m "feat(api): control de origen en toda escritura" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```
