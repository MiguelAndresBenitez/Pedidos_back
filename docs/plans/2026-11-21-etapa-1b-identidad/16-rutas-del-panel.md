# Tarea 16: Rutas del panel con ETag e If-Match

**Archivos:**
- Crear: `src/minutas/api/esquemas_del_panel.py`
- Crear: `src/minutas/api/rutas_del_panel.py`
- Crear: `src/minutas/api/version_http.py`
- Modificar: `src/minutas/api/app.py`
- Test: `tests/api/test_panel.py`

---

## Decisiones de diseño

**La sesión se aplica a todo el router `/api/v1/panel`** (`APIRouter(dependencies=...)`): ninguna ruta la puede olvidar. FastAPI resuelve la dependencia una sola vez por solicitud aunque las rutas también la pidan para leer el `local_id`, que sale de la sesión y nunca del cliente.

**`ETag`/`If-Match`:**
- Toda respuesta del panel lleva `ETag: "<versión>"` (fuerte; es la versión, no un hash del cuerpo).
- Toda escritura exige `If-Match`: sin la cabecera (o con un valor que no es una versión), `428 version_requerida`; con otra versión, `409 local_modificado_en_paralelo`, el mismo error que el bloqueo dentro de la transacción.
- `VersionRequerida` vive en `api/version_http.py`: la versión no es parte del agregado y solo la exige el borde HTTP.

**Rutas:** `GET /panel/local`; `PUT` de `/local/datos` (formulario entero; `descripcion` y `direccion` admiten `null`; WhatsApp en texto libre), `/local/hora-de-corte` y `/local/horarios` (`{"franjas": [...]}` con días de texto); `PUT` y `DELETE` de `/local/cierre-manual`. Todas responden la vista completa.

**La traducción** de `PanelDisponible`/`PanelSuspendido` a HTTP es un `match` exhaustivo; un local suspendido responde `{"estado": "suspendido", "slug", "nombre"}` y toda escritura, `403 local_suspendido`.

---

## Paso 1: Escribir el test que falla

`tests/api/test_panel.py`:

```python
from http import HTTPStatus

import httpx
import pytest

from minutas.composicion import crear_casos_de_uso
from minutas.locales.dominio.slug import Slug
from soporte.admin_en_memoria import CREDENCIAL_DE_ANA, SLUG, dar_de_alta_local_y_admin
from soporte.servicios_en_memoria import ServiciosEnMemoria

DATOS = {
    "nombre": "La Esquina de Ana",
    "descripcion": "Pizzas a la piedra",
    "direccion": None,
    "whatsapp": "0351 15-512-3456",
    "color": "#AA3300",
    "modalidades": ["retiro"],
}
VERSION_INICIAL = {"If-Match": '"0"'}


@pytest.fixture
async def admin(cliente: httpx.AsyncClient, memoria: ServiciosEnMemoria) -> httpx.AsyncClient:
    """El cliente con la sesión del admin iniciada (la cookie queda en el cliente)."""
    await dar_de_alta_local_y_admin(memoria)
    await cliente.post("/api/v1/auth/nonce")
    respuesta = await cliente.post("/api/v1/auth/google", json={"credencial": CREDENCIAL_DE_ANA})
    assert respuesta.status_code == HTTPStatus.OK
    return cliente


async def test_panel_sin_sesion_responde_401(cliente: httpx.AsyncClient) -> None:
    respuesta = await cliente.get("/api/v1/panel/local")

    assert respuesta.status_code == HTTPStatus.UNAUTHORIZED
    assert respuesta.json()["code"] == "sesion_requerida"


async def test_obtener_local_devuelve_la_vista_con_su_etag(admin: httpx.AsyncClient) -> None:
    respuesta = await admin.get("/api/v1/panel/local")

    assert respuesta.headers["etag"] == '"0"'
    assert respuesta.headers["cache-control"] == "no-store"
    cuerpo = respuesta.json()
    assert cuerpo["estado"] == "activo"
    assert cuerpo["slug"] == SLUG
    assert cuerpo["hora_de_corte"] == "06:00"
    assert cuerpo["cambio_pendiente"] is None
    assert cuerpo["cierre_manual"] is None
    assert cuerpo["horarios"] == []
    assert cuerpo["proxima_apertura"] is None


async def test_escribir_sin_if_match_responde_428(admin: httpx.AsyncClient) -> None:
    respuesta = await admin.put("/api/v1/panel/local/datos", json=DATOS)

    assert respuesta.status_code == HTTPStatus.PRECONDITION_REQUIRED
    assert respuesta.json()["code"] == "version_requerida"


async def test_actualizar_datos_normaliza_y_responde_el_etag_nuevo(
    admin: httpx.AsyncClient,
) -> None:
    respuesta = await admin.put("/api/v1/panel/local/datos", json=DATOS, headers=VERSION_INICIAL)

    assert respuesta.status_code == HTTPStatus.OK
    assert respuesta.headers["etag"] == '"1"'
    cuerpo = respuesta.json()
    assert cuerpo["whatsapp"] == "5493515123456"
    assert cuerpo["color"] == "#aa3300"
    assert cuerpo["modalidades"] == ["retiro"]


async def test_escribir_con_una_version_vieja_responde_409(admin: httpx.AsyncClient) -> None:
    # La compu y el celular: los dos leyeron la versión 0; el celular guarda primero.
    await admin.put("/api/v1/panel/local/datos", json=DATOS, headers=VERSION_INICIAL)

    respuesta = await admin.put(
        "/api/v1/panel/local/horarios", json={"franjas": []}, headers=VERSION_INICIAL
    )

    assert respuesta.status_code == HTTPStatus.CONFLICT
    assert respuesta.json()["code"] == "local_modificado_en_paralelo"


async def test_actualizar_datos_con_whatsapp_fijo_responde_422(admin: httpx.AsyncClient) -> None:
    fijo = {**DATOS, "whatsapp": "0351 4123456"}

    respuesta = await admin.put("/api/v1/panel/local/datos", json=fijo, headers=VERSION_INICIAL)

    assert respuesta.status_code == HTTPStatus.UNPROCESSABLE_ENTITY
    assert respuesta.json()["code"] == "whatsapp_invalido"


async def test_cambiar_hora_de_corte_queda_pendiente(admin: httpx.AsyncClient) -> None:
    respuesta = await admin.put(
        "/api/v1/panel/local/hora-de-corte",
        json={"hora_de_corte": "05:00"},
        headers=VERSION_INICIAL,
    )

    cuerpo = respuesta.json()
    assert cuerpo["hora_de_corte"] == "06:00"
    assert cuerpo["cambio_pendiente"] == {
        "zona_horaria": "America/Argentina/Buenos_Aires",
        "hora_de_corte": "05:00",
        "desde_jornada": "2026-11-07",
    }


async def test_reemplazar_horario_con_dias_de_texto_abre_el_local(
    admin: httpx.AsyncClient,
) -> None:
    # El reloj de prueba es el viernes 6/11 a las 21:00 de Buenos Aires.
    franjas = [{"dia": "viernes", "apertura": "20:00", "cierre": "23:30"}]

    respuesta = await admin.put(
        "/api/v1/panel/local/horarios", json={"franjas": franjas}, headers=VERSION_INICIAL
    )

    cuerpo = respuesta.json()
    assert cuerpo["horarios"] == franjas
    assert cuerpo["abierto_ahora"] is True


async def test_reemplazar_horario_con_un_dia_numerico_responde_422(
    admin: httpx.AsyncClient,
) -> None:
    franjas = [{"dia": 4, "apertura": "20:00", "cierre": "23:30"}]

    respuesta = await admin.put(
        "/api/v1/panel/local/horarios", json={"franjas": franjas}, headers=VERSION_INICIAL
    )

    assert respuesta.status_code == HTTPStatus.UNPROCESSABLE_ENTITY
    assert respuesta.json()["code"] == "solicitud_invalida"


async def test_cerrar_por_hoy_y_reabrir(admin: httpx.AsyncClient) -> None:
    cerrado = await admin.put(
        "/api/v1/panel/local/cierre-manual", json={"tipo": "por_hoy"}, headers=VERSION_INICIAL
    )
    assert cerrado.json()["cierre_manual"] == {"tipo": "por_hoy", "jornada": "2026-11-06"}

    reabierto = await admin.delete(
        "/api/v1/panel/local/cierre-manual", headers={"If-Match": cerrado.headers["etag"]}
    )
    assert reabierto.json()["cierre_manual"] is None
    assert reabierto.headers["etag"] == '"2"'


async def test_local_suspendido_muestra_el_aviso_y_no_se_modifica(
    admin: httpx.AsyncClient, memoria: ServiciosEnMemoria
) -> None:
    await crear_casos_de_uso(memoria.servicios).suspender_local.ejecutar(Slug(SLUG))

    vista = await admin.get("/api/v1/panel/local")
    assert vista.json() == {"estado": "suspendido", "slug": SLUG, "nombre": "La Esquina"}
    respuesta = await admin.put(
        "/api/v1/panel/local/datos", json=DATOS, headers={"If-Match": vista.headers["etag"]}
    )
    assert respuesta.status_code == HTTPStatus.FORBIDDEN
    assert respuesta.json()["code"] == "local_suspendido"


async def test_el_local_sale_de_la_sesion_aunque_el_cliente_mande_otro(
    admin: httpx.AsyncClient,
) -> None:
    respuesta = await admin.get("/api/v1/panel/local", params={"local_id": "otro", "slug": "x"})

    assert respuesta.json()["slug"] == SLUG
```

## Paso 2: Correr el test y ver que falla

Run: `uv run pytest tests/api/test_panel.py -v`
Expected: FAIL: `assert <HTTPStatus.NOT_FOUND: 404> == <HTTPStatus.UNAUTHORIZED: 401>`

## Paso 3: Implementación

`src/minutas/api/app.py` (cambios):

```diff
@@ -13,6 +13,7 @@ from minutas.api.middleware_de_solicitud import MiddlewareDeSolicitud
 from minutas.api.rutas_de_auth import router_de_auth
 from minutas.api.rutas_de_imagenes import router_de_imagenes
 from minutas.api.rutas_de_tiendas import router_de_tiendas
+from minutas.api.rutas_del_panel import router_del_panel
 from minutas.api.salud import router_de_salud
 from minutas.compartido.infraestructura.configuracion import Configuracion
 from minutas.compartido.infraestructura.registro import configurar_registro
@@ -39,6 +40,7 @@ def crear_app(configuracion: Configuracion, servicios: Servicios) -> FastAPI:
     app.include_router(router_de_tiendas)
     app.include_router(router_de_imagenes)
     app.include_router(router_de_auth)
+    app.include_router(router_del_panel)
     registrar_manejadores_de_errores(app)
     app.add_exception_handler(SesionRequerida, manejar_sesion_requerida)
     return app
```

`src/minutas/api/esquemas_del_panel.py`:

```python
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
```

`src/minutas/api/rutas_del_panel.py`:

```python
"""Rutas del panel del admin: el local sale de la sesión, nunca de un parámetro del cliente.

La dependencia de la sesión se aplica a todo el router: ninguna ruta del panel la puede
olvidar. Toda escritura exige `If-Match` y responde la vista completa con el `ETag` nuevo.
"""

from fastapi import APIRouter, Depends, Response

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
from minutas.api.version_http import VersionEsperada, poner_etag
from minutas.locales.aplicacion.vista_del_panel import VistaDelPanel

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
```

`src/minutas/api/version_http.py`:

```python
"""La versión del local en HTTP: `ETag` en las respuestas, `If-Match` en las escrituras."""

import re
from typing import Annotated

from fastapi import Depends, Request, Response

from minutas.compartido.dominio.errores import PrecondicionRequerida
from minutas.locales.aplicacion.version_del_local import VersionDelLocal

# Un ETag fuerte con la versión: `"3"`. No es un hash del cuerpo, es la versión del local.
PATRON_DE_ETAG = re.compile(r'"([0-9]{1,9})"')


class VersionRequerida(PrecondicionRequerida):
    """Una escritura del panel sin `If-Match`: no se sabe sobre qué versión se editó.

    Vive en el borde HTTP: la versión no es parte del agregado y solo la API la exige.
    """

    codigo = "version_requerida"


def poner_etag(response: Response, version: VersionDelLocal) -> None:
    response.headers["ETag"] = f'"{version}"'


def leer_if_match(request: Request) -> VersionDelLocal:
    """Sin `If-Match`, o con un valor que no es una versión: 428 `version_requerida`."""
    encontrado = PATRON_DE_ETAG.fullmatch(request.headers.get("if-match", "").strip())
    if encontrado is None:
        raise VersionRequerida(
            'Mandá la versión del local que estás editando en If-Match (por ejemplo "3")'
        )
    return VersionDelLocal(int(encontrado.group(1)))


VersionEsperada = Annotated[VersionDelLocal, Depends(leer_if_match)]
```

## Paso 4: Correr los tests y ver que pasan

Run: `uv run pytest tests/api/test_panel.py -v && uv run ruff check && uv run ruff format --check && uv run mypy && uv run pytest`
Expected: PASS, ruff y mypy limpios, y la suite completa en `451 passed`

## Paso 5: Commit

```bash
git add src/minutas/api/app.py src/minutas/api/esquemas_del_panel.py src/minutas/api/rutas_del_panel.py src/minutas/api/version_http.py tests/api/test_panel.py
git commit -m "feat(api): rutas del panel con etag e if-match" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```
