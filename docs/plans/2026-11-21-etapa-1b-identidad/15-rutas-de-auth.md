# Tarea 15: Rutas de autenticación y cookies

**Archivos:**
- Crear: `src/minutas/api/cookies.py`
- Crear: `src/minutas/api/esquemas_de_auth.py`
- Crear: `src/minutas/api/rutas_de_auth.py`
- Crear: `tests/soporte/admin_en_memoria.py`
- Modificar: `src/minutas/api/app.py`
- Modificar: `src/minutas/api/dependencias.py`
- Modificar: `src/minutas/api/errores_http.py`
- Modificar: `tests/soporte/identidad_en_memoria.py`
- Test: `tests/api/test_auth.py`

---

## Decisiones de diseño

**Las cookies:** `__Host-sesion` y `__Host-nonce_de_login` (15 minutos), `HttpOnly; Secure; SameSite=Lax; Path=/`. El prefijo va siempre, también en desarrollo y en los tests.

**Rutas:**
- `POST /auth/nonce`: pone la cookie del secreto y responde `{"nonce": "<sha-256>"}`.
- `POST /auth/google` (`{"credencial"}`, hasta 8.192 caracteres): responde `{usuario_id, email, rol}` y la cookie de sesión, y cierra la sesión que el navegador traía, si traía.
- **Salga bien o mal, incluso con un error inesperado, la respuesta del login borra la cookie del nonce.** Por eso el error se traduce en la ruta (`crear_respuesta_de_error`, la misma traducción que los manejadores) en lugar de dejarlo al manejador global. El servidor no recuerda los nonces: borrar la cookie hace que el navegador no lo reuse, no impide reintentar a quien guarde cookie y credencial dentro de los 15 minutos.
- `GET /auth/me`: el usuario de la sesión, sin datos del local (Identidad no conoce Locales).
- `POST /auth/logout`: `204` también sin sesión.

**`SesionRequerida` borra la cookie de sesión:** un manejador propio (Starlette elige el de la clase más específica) agrega `Max-Age=0` y `Cache-Control: no-store`.

**`SesionInyectada`:** lee la cookie y ejecuta `ObtenerSesionVigente`; sin cookie, 401 sin consultar la base.

**`Cache-Control: no-store`** en todo el router de auth: las respuestas tienen datos de la sesión.

**La IP:** la columna es `inet`; lo que no sea una IP se guarda nulo.

---

## Paso 1: Escribir el test que falla

`tests/api/test_auth.py`:

```python
import hashlib
from datetime import timedelta
from http import HTTPStatus

import httpx
import pytest

from soporte.admin_en_memoria import CREDENCIAL_DE_ANA, EMAIL, dar_de_alta_local_y_admin
from soporte.servicios_en_memoria import ServiciosEnMemoria

ATRIBUTOS_DE_COOKIE = ("HttpOnly", "Path=/", "SameSite=lax", "Secure")


@pytest.fixture(autouse=True)
async def local_con_admin(memoria: ServiciosEnMemoria) -> None:
    await dar_de_alta_local_y_admin(memoria)


def cookie(respuesta: httpx.Response, nombre: str) -> str:
    [valor] = [c for c in respuesta.headers.get_list("set-cookie") if c.startswith(f"{nombre}=")]
    return valor


async def iniciar_sesion(cliente: httpx.AsyncClient, credencial: str) -> httpx.Response:
    await cliente.post("/api/v1/auth/nonce")
    return await cliente.post("/api/v1/auth/google", json={"credencial": credencial})


async def test_nonce_es_el_hash_del_secreto_de_su_cookie(cliente: httpx.AsyncClient) -> None:
    respuesta = await cliente.post("/api/v1/auth/nonce")

    assert respuesta.status_code == HTTPStatus.OK
    secreto = respuesta.cookies["__Host-nonce_de_login"]
    assert respuesta.json() == {"nonce": hashlib.sha256(secreto.encode()).hexdigest()}
    nonce = cookie(respuesta, "__Host-nonce_de_login")
    for atributo in (*ATRIBUTOS_DE_COOKIE, "Max-Age=900"):
        assert atributo in nonce


async def test_iniciar_sesion_pone_la_sesion_y_borra_el_nonce(
    cliente: httpx.AsyncClient, memoria: ServiciosEnMemoria
) -> None:
    nonce = (await cliente.post("/api/v1/auth/nonce")).json()["nonce"]

    respuesta = await cliente.post("/api/v1/auth/google", json={"credencial": CREDENCIAL_DE_ANA})

    assert respuesta.status_code == HTTPStatus.OK
    assert memoria.verificador.ultimo_nonce == nonce
    sesion = cookie(respuesta, "__Host-sesion")
    for atributo in (*ATRIBUTOS_DE_COOKIE, "Max-Age=2592000"):
        assert atributo in sesion
    assert "Max-Age=0" in cookie(respuesta, "__Host-nonce_de_login")
    cuerpo = respuesta.json()
    assert cuerpo["email"] == EMAIL
    assert cuerpo["rol"] == "admin"
    assert respuesta.headers["cache-control"] == "no-store"


async def test_iniciar_sesion_sin_la_cookie_del_nonce_responde_401(
    cliente: httpx.AsyncClient,
) -> None:
    respuesta = await cliente.post("/api/v1/auth/google", json={"credencial": CREDENCIAL_DE_ANA})

    assert respuesta.status_code == HTTPStatus.UNAUTHORIZED
    assert respuesta.json()["code"] == "token_invalido"


async def test_iniciar_sesion_fallido_tambien_borra_el_nonce(cliente: httpx.AsyncClient) -> None:
    respuesta = await iniciar_sesion(cliente, "credencial-falsa")

    assert respuesta.status_code == HTTPStatus.UNAUTHORIZED
    assert "Max-Age=0" in cookie(respuesta, "__Host-nonce_de_login")
    assert "__Host-sesion" not in respuesta.headers.get("set-cookie", "")


async def test_iniciar_sesion_no_revela_quien_esta_dado_de_alta(
    cliente: httpx.AsyncClient, memoria: ServiciosEnMemoria
) -> None:
    await iniciar_sesion(cliente, CREDENCIAL_DE_ANA)
    memoria.verificador.registrar("desconocido", "sub-x", "nadie@ejemplo.com")
    memoria.verificador.registrar("otra-cuenta-de-ana", "sub-y", EMAIL)

    desconocido = await iniciar_sesion(cliente, "desconocido")
    otra_cuenta = await iniciar_sesion(cliente, "otra-cuenta-de-ana")

    for respuesta in (desconocido, otra_cuenta):
        assert respuesta.status_code == HTTPStatus.FORBIDDEN
        assert respuesta.json()["code"] == "usuario_no_habilitado"
    assert desconocido.json()["detail"] == otra_cuenta.json()["detail"]


async def test_iniciar_sesion_con_google_caido_responde_503(
    cliente: httpx.AsyncClient, memoria: ServiciosEnMemoria
) -> None:
    memoria.verificador.google_caido = True

    respuesta = await iniciar_sesion(cliente, CREDENCIAL_DE_ANA)

    assert respuesta.status_code == HTTPStatus.SERVICE_UNAVAILABLE
    assert respuesta.json()["code"] == "servicio_de_google_no_disponible"


async def test_me_con_sesion_devuelve_el_usuario(cliente: httpx.AsyncClient) -> None:
    usuario_id = (await iniciar_sesion(cliente, CREDENCIAL_DE_ANA)).json()["usuario_id"]

    respuesta = await cliente.get("/api/v1/auth/me")

    assert respuesta.json() == {"usuario_id": usuario_id, "email": EMAIL, "rol": "admin"}


async def test_me_sin_sesion_responde_401_y_borra_la_cookie(cliente: httpx.AsyncClient) -> None:
    respuesta = await cliente.get("/api/v1/auth/me")

    assert respuesta.status_code == HTTPStatus.UNAUTHORIZED
    assert respuesta.json()["code"] == "sesion_requerida"
    assert "Max-Age=0" in cookie(respuesta, "__Host-sesion")


async def test_me_con_la_sesion_vencida_responde_401(
    cliente: httpx.AsyncClient, memoria: ServiciosEnMemoria
) -> None:
    await iniciar_sesion(cliente, CREDENCIAL_DE_ANA)
    memoria.reloj.avanzar(timedelta(days=8))

    respuesta = await cliente.get("/api/v1/auth/me")

    assert respuesta.status_code == HTTPStatus.UNAUTHORIZED


async def test_logout_borra_la_sesion_y_es_idempotente(
    cliente: httpx.AsyncClient, memoria: ServiciosEnMemoria
) -> None:
    await iniciar_sesion(cliente, CREDENCIAL_DE_ANA)

    respuesta = await cliente.post("/api/v1/auth/logout")
    otra_vez = await cliente.post("/api/v1/auth/logout")

    assert respuesta.status_code == otra_vez.status_code == HTTPStatus.NO_CONTENT
    assert "Max-Age=0" in cookie(respuesta, "__Host-sesion")
    assert memoria.identidad.estado.sesiones == {}


async def test_iniciar_sesion_con_un_error_inesperado_tambien_borra_el_nonce(
    cliente: httpx.AsyncClient, memoria: ServiciosEnMemoria, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def romper(credencial: str, nonce_esperado: str) -> None:
        raise RuntimeError("la base no responde")

    monkeypatch.setattr(memoria.verificador, "verificar", romper)

    respuesta = await iniciar_sesion(cliente, CREDENCIAL_DE_ANA)

    assert respuesta.status_code == HTTPStatus.INTERNAL_SERVER_ERROR
    assert "Max-Age=0" in cookie(respuesta, "__Host-nonce_de_login")


async def test_iniciar_sesion_de_nuevo_cierra_la_sesion_anterior(
    cliente: httpx.AsyncClient, memoria: ServiciosEnMemoria
) -> None:
    await iniciar_sesion(cliente, CREDENCIAL_DE_ANA)
    await iniciar_sesion(cliente, CREDENCIAL_DE_ANA)

    assert len(memoria.identidad.estado.sesiones) == 1


async def test_el_401_de_sesion_no_se_guarda_en_cache(cliente: httpx.AsyncClient) -> None:
    respuesta = await cliente.get("/api/v1/auth/me")

    assert respuesta.headers["cache-control"] == "no-store"


async def test_una_credencial_gigante_responde_422(cliente: httpx.AsyncClient) -> None:
    await cliente.post("/api/v1/auth/nonce")

    respuesta = await cliente.post("/api/v1/auth/google", json={"credencial": "x" * 9000})

    assert respuesta.status_code == HTTPStatus.UNPROCESSABLE_ENTITY
```

`tests/soporte/admin_en_memoria.py`:

```python
"""Un local con su admin invitado en los dobles en memoria, listo para iniciar sesión."""

from minutas.composicion import crear_casos_de_uso
from minutas.identidad.dominio.email import Email
from minutas.locales.dominio.modalidad import Modalidad
from minutas.locales.dominio.slug import Slug
from minutas.locales.dominio.whatsapp import Whatsapp
from soporte.servicios_en_memoria import ServiciosEnMemoria

SLUG = "la-esquina"
EMAIL = "ana@ejemplo.com"
CREDENCIAL_DE_ANA = "credencial-de-ana"


async def dar_de_alta_local_y_admin(memoria: ServiciosEnMemoria) -> None:
    casos = crear_casos_de_uso(memoria.servicios)
    await casos.dar_de_alta_local.ejecutar(
        Slug(SLUG), "La Esquina", Whatsapp("5493515123456"), frozenset(Modalidad)
    )
    await casos.dar_de_alta_admin.ejecutar(SLUG, Email(EMAIL))
    memoria.verificador.registrar(CREDENCIAL_DE_ANA, "sub-de-ana", EMAIL)
```

`tests/soporte/identidad_en_memoria.py` (cambios):

```diff
@@ -9,7 +9,11 @@ from typing import Self
 
 from minutas.compartido.dominio.local_id import LocalId
 from minutas.identidad.dominio.email import Email
-from minutas.identidad.dominio.errores import AdminYaInvitado, TokenInvalido
+from minutas.identidad.dominio.errores import (
+    AdminYaInvitado,
+    ServicioDeGoogleNoDisponible,
+    TokenInvalido,
+)
 from minutas.identidad.dominio.identidad_verificada import IdentidadVerificada
 from minutas.identidad.dominio.membresia import Membresia
 from minutas.identidad.dominio.sesion import (
@@ -165,12 +169,15 @@ class VerificadorFalso:
     def __init__(self) -> None:
         self.identidades: dict[str, IdentidadVerificada] = {}
         self.ultimo_nonce: str | None = None
+        self.google_caido = False
 
     def registrar(self, credencial: str, sub: str, email: str) -> None:
         self.identidades[credencial] = IdentidadVerificada(sub, Email(email))
 
     async def verificar(self, credencial: str, nonce_esperado: str) -> IdentidadVerificada:
         self.ultimo_nonce = nonce_esperado
+        if self.google_caido:
+            raise ServicioDeGoogleNoDisponible("Google no responde")
         identidad = self.identidades.get(credencial)
         if identidad is None:
             raise TokenInvalido("La credencial de Google no es válida")
```

## Paso 2: Correr el test y ver que falla

Run: `uv run pytest tests/api/test_auth.py -v`
Expected: FAIL con `ModuleNotFoundError: No module named 'soporte.admin_en_memoria'`

## Paso 3: Implementación

`src/minutas/api/app.py` (cambios):

```diff
@@ -6,15 +6,18 @@ from contextlib import asynccontextmanager
 from fastapi import FastAPI
 
 from minutas import __version__
+from minutas.api.cookies import manejar_sesion_requerida
 from minutas.api.errores_http import registrar_manejadores_de_errores
 from minutas.api.middleware_de_origen import MiddlewareDeOrigen
 from minutas.api.middleware_de_solicitud import MiddlewareDeSolicitud
+from minutas.api.rutas_de_auth import router_de_auth
 from minutas.api.rutas_de_imagenes import router_de_imagenes
 from minutas.api.rutas_de_tiendas import router_de_tiendas
 from minutas.api.salud import router_de_salud
 from minutas.compartido.infraestructura.configuracion import Configuracion
 from minutas.compartido.infraestructura.registro import configurar_registro
 from minutas.composicion import Servicios, crear_casos_de_uso, crear_servicios
+from minutas.identidad.dominio.errores import SesionRequerida
 
 
 def crear_app(configuracion: Configuracion, servicios: Servicios) -> FastAPI:
@@ -35,7 +38,9 @@ def crear_app(configuracion: Configuracion, servicios: Servicios) -> FastAPI:
     app.include_router(router_de_salud)
     app.include_router(router_de_tiendas)
     app.include_router(router_de_imagenes)
+    app.include_router(router_de_auth)
     registrar_manejadores_de_errores(app)
+    app.add_exception_handler(SesionRequerida, manejar_sesion_requerida)
     return app
```

`src/minutas/api/cookies.py`:

```python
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
```

`src/minutas/api/dependencias.py` (cambios):

```diff
@@ -1,4 +1,4 @@
-"""Dependencias de FastAPI: casos de uso, la hora de la solicitud y el lector de imágenes.
+"""Dependencias de FastAPI: casos de uso, la hora, el lector de imágenes y la sesión del panel.
 
 Las rutas no reciben `Servicios` entero: piden solo lo que usan.
 """
@@ -6,9 +6,12 @@ Las rutas no reciben `Servicios` entero: piden solo lo que usan.
 from datetime import datetime
 from typing import Annotated, cast
 
-from fastapi import Depends, Request
+from fastapi import Depends, Request, Response
 
+from minutas.api.cookies import COOKIE_DE_SESION, leer_cookie
 from minutas.composicion import CasosDeUso, Servicios
+from minutas.identidad.aplicacion.sesion_del_panel import SesionDelPanel
+from minutas.identidad.dominio.errores import SesionRequerida
 from minutas.locales.aplicacion.lector_de_imagenes import LectorDeImagenes
 
 
@@ -37,3 +40,21 @@ def obtener_lector_de_imagenes(servicios: ServiciosInyectados) -> LectorDeImagen
 
 
 LectorInyectado = Annotated[LectorDeImagenes, Depends(obtener_lector_de_imagenes)]
+
+
+async def obtener_sesion_del_panel(
+    request: Request, casos: CasosInyectados, ahora: AhoraInyectado
+) -> SesionDelPanel:
+    """Sin cookie, o con una sesión desconocida o vencida: 401 `sesion_requerida`."""
+    token = leer_cookie(request, COOKIE_DE_SESION)
+    if token is None:
+        raise SesionRequerida()
+    return await casos.obtener_sesion_vigente.ejecutar(token, ahora)
+
+
+SesionInyectada = Annotated[SesionDelPanel, Depends(obtener_sesion_del_panel)]
+
+
+def sin_cache(response: Response) -> None:
+    """Las respuestas con datos de la sesión no se guardan en ninguna caché."""
+    response.headers["Cache-Control"] = "no-store"
```

`src/minutas/api/errores_http.py` (cambios):

```diff
@@ -74,11 +74,14 @@ def crear_problema(
     )
 
 
-async def manejar_error_de_dominio(_: Request, excepcion: Exception) -> JSONResponse:
-    error = cast(ErrorDeDominio, excepcion)
+def crear_problema_de_dominio(error: ErrorDeDominio) -> JSONResponse:
     return crear_problema(obtener_estado_por_error(error), error.codigo, error.mensaje)
 
 
+async def manejar_error_de_dominio(_: Request, excepcion: Exception) -> JSONResponse:
+    return crear_problema_de_dominio(cast(ErrorDeDominio, excepcion))
+
+
 async def manejar_error_http(_: Request, excepcion: Exception) -> JSONResponse:
     error = cast(HTTPException, excepcion)
     codigo = CODIGOS_POR_ESTADO_HTTP.get(error.status_code, "error_http")
@@ -97,7 +100,7 @@ async def manejar_solicitud_invalida(_: Request, excepcion: Exception) -> JSONRe
     )
 
 
-async def manejar_error_inesperado(_: Request, excepcion: Exception) -> JSONResponse:
+def crear_problema_inesperado(excepcion: Exception) -> JSONResponse:
     structlog.get_logger().error("error_no_controlado", exc_info=excepcion)
     respuesta = crear_problema(
         HTTPStatus.INTERNAL_SERVER_ERROR, "error_interno", "Ocurrió un error inesperado"
@@ -106,6 +109,17 @@ async def manejar_error_inesperado(_: Request, excepcion: Exception) -> JSONResp
     return respuesta
 
 
+async def manejar_error_inesperado(_: Request, excepcion: Exception) -> JSONResponse:
+    return crear_problema_inesperado(excepcion)
+
+
+def crear_respuesta_de_error(excepcion: Exception) -> JSONResponse:
+    """La misma traducción que los manejadores, para una ruta que tiene que retocar el error."""
+    if isinstance(excepcion, ErrorDeDominio):
+        return crear_problema_de_dominio(excepcion)
+    return crear_problema_inesperado(excepcion)
+
+
 def registrar_manejadores_de_errores(app: FastAPI) -> None:
     app.add_exception_handler(ErrorDeDominio, manejar_error_de_dominio)
     app.add_exception_handler(HTTPException, manejar_error_http)
```

`src/minutas/api/esquemas_de_auth.py`:

```python
"""Esquemas HTTP de la autenticación."""

from pydantic import BaseModel, Field

from minutas.identidad.aplicacion.sesion_del_panel import SesionDelPanel
from minutas.identidad.dominio.membresia import Rol


class NonceHttp(BaseModel):
    nonce: str


class CredencialHttp(BaseModel):
    # Un ID token de Google ronda los 1.500 caracteres.
    credencial: str = Field(max_length=8192)


class UsuarioDeLaSesionHttp(BaseModel):
    """Identidad no conoce Locales: el panel pide el local aparte (`GET /panel/local`)."""

    usuario_id: str
    email: str
    rol: Rol

    @classmethod
    def desde_sesion(cls, sesion: SesionDelPanel) -> "UsuarioDeLaSesionHttp":
        return cls(usuario_id=str(sesion.usuario_id), email=sesion.email.valor, rol=sesion.rol)
```

`src/minutas/api/rutas_de_auth.py`:

```python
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
```

## Paso 4: Correr los tests y ver que pasan

Run: `uv run pytest tests/api/test_auth.py -v && uv run ruff check && uv run ruff format --check && uv run mypy && uv run pytest`
Expected: PASS, ruff y mypy limpios, y la suite completa en `439 passed`

## Paso 5: Commit

```bash
git add src/minutas/api/app.py src/minutas/api/cookies.py src/minutas/api/dependencias.py src/minutas/api/errores_http.py src/minutas/api/esquemas_de_auth.py src/minutas/api/rutas_de_auth.py tests/api/test_auth.py tests/soporte/admin_en_memoria.py tests/soporte/identidad_en_memoria.py
git commit -m "feat(api): nonce, login con google, sesión actual y logout" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```
