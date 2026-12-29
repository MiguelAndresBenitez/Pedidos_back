# Tarea 17: Subida de imágenes leyendo el stream

**Archivos:**
- Crear: `src/minutas/api/lectura_de_archivo.py`
- Modificar: `src/minutas/api/rutas_del_panel.py`
- Test: `tests/api/test_subida_de_imagenes.py`

---

## Decisiones de diseño

**¿Por qué sin `UploadFile`?** FastAPI lee y guarda el cuerpo de un formulario antes de resolver las dependencias: la sesión no lo cortaría a tiempo. La ruta solo depende de la sesión y del `If-Match`; le pasa al caso de uso una función que lee el cuerpo, y el caso de uso la llama después de comparar la versión y la suspensión (tarea 12).

**¿Cómo lee?** Con el `MultipartParser` de `python-multipart`, contando dos cosas:
- el campo `archivo`, hasta los 2 MB;
- el cuerpo entero, hasta los 2 MB más 16 KB de encabezados, así otra parte del formulario tampoco se lee sin tope.

Al pasarse corta con `422 imagen_demasiado_grande`, sin leer el resto. Un `Content-Length` mayor al límite se rechaza antes de leer. Cada encabezado de parte tiene un tope de 1 KB; un cuerpo que no es multipart, mal armado o sin el campo `archivo` es `422 imagen_invalida`.

**Además:** el proxy limita el cuerpo de toda solicitud (`client_max_body_size`), como segunda defensa (README, tarea 20).

---

## Paso 1: Escribir el test que falla

`tests/api/test_subida_de_imagenes.py`:

```python
from collections.abc import AsyncIterator
from http import HTTPStatus

import httpx
import pytest

from soporte.admin_en_memoria import CREDENCIAL_DE_ANA, dar_de_alta_local_y_admin
from soporte.servicios_en_memoria import ServiciosEnMemoria

VERSION_INICIAL = {"If-Match": '"0"'}
MAS_DE_2_MB = b"x" * (2 * 1024 * 1024 + 1)


@pytest.fixture
async def admin(cliente: httpx.AsyncClient, memoria: ServiciosEnMemoria) -> httpx.AsyncClient:
    await dar_de_alta_local_y_admin(memoria)
    await cliente.post("/api/v1/auth/nonce")
    await cliente.post("/api/v1/auth/google", json={"credencial": CREDENCIAL_DE_ANA})
    return cliente


async def test_subir_logo_responde_la_vista_con_su_url_y_el_etag_nuevo(
    admin: httpx.AsyncClient, memoria: ServiciosEnMemoria
) -> None:
    respuesta = await admin.post(
        "/api/v1/panel/local/logo",
        files={"archivo": ("logo.png", b"imagen", "image/png")},
        headers=VERSION_INICIAL,
    )

    assert respuesta.status_code == HTTPStatus.OK
    assert respuesta.headers["etag"] == '"1"'
    [(nombre, contenido)] = memoria.almacen.imagenes.items()
    assert contenido == b"webp 512x512:imagen"
    assert respuesta.json()["logo_url"] == f"/api/v1/imagenes/{nombre}"


async def test_subir_sin_sesion_responde_401_sin_leer_la_imagen(
    cliente: httpx.AsyncClient, memoria: ServiciosEnMemoria
) -> None:
    respuesta = await cliente.post(
        "/api/v1/panel/local/logo",
        files={"archivo": ("logo.png", b"imagen", "image/png")},
        headers=VERSION_INICIAL,
    )

    assert respuesta.status_code == HTTPStatus.UNAUTHORIZED
    assert memoria.almacen.imagenes == {}


async def test_subir_sin_if_match_responde_428(admin: httpx.AsyncClient) -> None:
    respuesta = await admin.post(
        "/api/v1/panel/local/portada", files={"archivo": ("p.jpg", b"imagen", "image/jpeg")}
    )

    assert respuesta.status_code == HTTPStatus.PRECONDITION_REQUIRED


async def test_subir_mas_de_2_mb_responde_422(
    admin: httpx.AsyncClient, memoria: ServiciosEnMemoria
) -> None:
    respuesta = await admin.post(
        "/api/v1/panel/local/portada",
        files={"archivo": ("p.jpg", MAS_DE_2_MB, "image/jpeg")},
        headers=VERSION_INICIAL,
    )

    assert respuesta.status_code == HTTPStatus.UNPROCESSABLE_ENTITY
    assert respuesta.json()["code"] == "imagen_demasiado_grande"
    assert memoria.almacen.imagenes == {}


async def test_subir_en_partes_sin_largo_corta_al_pasar_los_2_mb(
    admin: httpx.AsyncClient, memoria: ServiciosEnMemoria
) -> None:
    async def cuerpo_sin_largo() -> AsyncIterator[bytes]:
        yield (
            b'--limite\r\nContent-Disposition: form-data; name="archivo"; filename="a.jpg"\r\n'
            b"Content-Type: image/jpeg\r\n\r\n"
        )
        for _ in range(40):
            yield b"x" * 65536
        yield b"\r\n--limite--\r\n"

    respuesta = await admin.post(
        "/api/v1/panel/local/logo",
        content=cuerpo_sin_largo(),
        headers={**VERSION_INICIAL, "Content-Type": "multipart/form-data; boundary=limite"},
    )

    assert "content-length" not in respuesta.request.headers
    assert respuesta.status_code == HTTPStatus.UNPROCESSABLE_ENTITY
    assert respuesta.json()["code"] == "imagen_demasiado_grande"


@pytest.mark.parametrize(
    ("contenido", "tipo"),
    [
        (b'{"archivo": "x"}', "application/json"),
        (
            b'--limite\r\nContent-Disposition: form-data; name="otro"\r\n\r\nx\r\n--limite--\r\n',
            "multipart/form-data; boundary=limite",
        ),
    ],
    ids=["no es un formulario", "sin el campo archivo"],
)
async def test_subir_sin_el_campo_archivo_responde_422(
    admin: httpx.AsyncClient, contenido: bytes, tipo: str
) -> None:
    respuesta = await admin.post(
        "/api/v1/panel/local/logo",
        content=contenido,
        headers={**VERSION_INICIAL, "Content-Type": tipo},
    )

    assert respuesta.status_code == HTTPStatus.UNPROCESSABLE_ENTITY
    assert respuesta.json()["code"] == "imagen_invalida"


async def test_subir_otra_parte_gigante_en_partes_tambien_corta(
    admin: httpx.AsyncClient,
) -> None:
    async def cuerpo_sin_largo() -> AsyncIterator[bytes]:
        yield b'--limite\r\nContent-Disposition: form-data; name="otro"\r\n\r\n'
        for _ in range(40):
            yield b"x" * 65536
        yield b"\r\n--limite--\r\n"

    respuesta = await admin.post(
        "/api/v1/panel/local/logo",
        content=cuerpo_sin_largo(),
        headers={**VERSION_INICIAL, "Content-Type": "multipart/form-data; boundary=limite"},
    )

    assert respuesta.status_code == HTTPStatus.UNPROCESSABLE_ENTITY
    assert respuesta.json()["code"] == "imagen_demasiado_grande"


async def test_subir_con_un_encabezado_de_parte_gigante_responde_422(
    admin: httpx.AsyncClient,
) -> None:
    contenido = (
        b'--limite\r\nContent-Disposition: form-data; name="archivo"; filename="'
        + b"a" * 5000
        + b'"\r\n\r\nx\r\n--limite--\r\n'
    )

    respuesta = await admin.post(
        "/api/v1/panel/local/logo",
        content=contenido,
        headers={**VERSION_INICIAL, "Content-Type": "multipart/form-data; boundary=limite"},
    )

    assert respuesta.status_code == HTTPStatus.UNPROCESSABLE_ENTITY
    assert respuesta.json()["code"] == "imagen_invalida"


async def test_subir_con_una_version_vieja_responde_409_sin_procesar(
    admin: httpx.AsyncClient, memoria: ServiciosEnMemoria
) -> None:
    respuesta = await admin.post(
        "/api/v1/panel/local/logo",
        files={"archivo": ("logo.png", b"imagen", "image/png")},
        headers={"If-Match": '"7"'},
    )

    assert respuesta.status_code == HTTPStatus.CONFLICT
    assert memoria.almacen.imagenes == {}
```

## Paso 2: Correr el test y ver que falla

Run: `uv run pytest tests/api/test_subida_de_imagenes.py -v`
Expected: FAIL: `assert <HTTPStatus.NOT_FOUND: 404> == <HTTPStatus.OK: 200>`

## Paso 3: Implementación

`src/minutas/api/lectura_de_archivo.py`:

```python
"""Lee el archivo de un formulario multipart desde el stream, cortando al pasar el límite.

La ruta no declara `UploadFile` ni `Form`: FastAPI leería y guardaría todo el cuerpo antes de
resolver la sesión. Así, primero se valida la sesión y después se lee, contando los bytes.
"""

from fastapi import Request
from python_multipart.exceptions import MultipartParseError
from python_multipart.multipart import MultipartParser, parse_options_header

from minutas.locales.dominio.errores import ImagenDemasiadoGrande, ImagenInvalida

DETALLE_DEMASIADO_GRANDE = "La imagen supera los 2 MB"
# Lo que ocupan los encabezados del formulario alrededor del archivo.
MARGEN_DEL_FORMULARIO = 16 * 1024
# Tope de cada encabezado de parte (nombre o valor): ninguno legítimo se acerca.
LARGO_MAXIMO_DE_ENCABEZADO = 1024


class ArchivoDelFormulario:
    """Callbacks del parser: junta las partes del campo pedido y cuenta los bytes."""

    def __init__(self, campo: str, tamanio_maximo: int) -> None:
        self._campo = campo.encode()
        self._tamanio_maximo = tamanio_maximo
        self._partes: list[bytes] = []
        self._tamanio = 0
        self._encabezado = b""
        self._valor = b""
        self._encabezados: dict[bytes, bytes] = {}
        self._es_el_campo = False
        self.encontrado = False

    def contenido(self) -> bytes:
        return b"".join(self._partes)

    def al_empezar_parte(self) -> None:
        self._encabezados = {}

    def al_leer_nombre_de_encabezado(self, datos: bytes, inicio: int, fin: int) -> None:
        self._encabezado = acotar(self._encabezado + datos[inicio:fin])

    def al_leer_valor_de_encabezado(self, datos: bytes, inicio: int, fin: int) -> None:
        self._valor = acotar(self._valor + datos[inicio:fin])

    def al_terminar_encabezado(self) -> None:
        self._encabezados[self._encabezado.lower()] = self._valor
        self._encabezado, self._valor = b"", b""

    def al_terminar_encabezados(self) -> None:
        _, opciones = parse_options_header(self._encabezados.get(b"content-disposition", b""))
        self._es_el_campo = opciones.get(b"name") == self._campo
        self.encontrado = self.encontrado or self._es_el_campo

    def al_leer_datos(self, datos: bytes, inicio: int, fin: int) -> None:
        if not self._es_el_campo:
            return
        self._tamanio += fin - inicio
        if self._tamanio > self._tamanio_maximo:
            raise ImagenDemasiadoGrande(DETALLE_DEMASIADO_GRANDE)
        self._partes.append(datos[inicio:fin])


def acotar(encabezado: bytes) -> bytes:
    if len(encabezado) > LARGO_MAXIMO_DE_ENCABEZADO:
        raise ImagenInvalida("El formulario de la imagen trae un encabezado demasiado largo")
    return encabezado


async def leer_archivo_del_formulario(request: Request, campo: str, tamanio_maximo: int) -> bytes:
    """Lanza `ImagenDemasiadoGrande` (422) al pasar el límite, sin leer el resto, e
    `ImagenInvalida` (422) si el cuerpo no es un formulario con ese campo.

    Cuenta dos cosas: el campo pedido (hasta el tamaño máximo) y el cuerpo entero (hasta el
    máximo más el margen), así otra parte del formulario tampoco se lee sin tope.
    """
    tope_del_cuerpo = tamanio_maximo + MARGEN_DEL_FORMULARIO
    declarado = request.headers.get("content-length", "")
    if declarado.isdigit() and int(declarado) > tope_del_cuerpo:
        raise ImagenDemasiadoGrande(DETALLE_DEMASIADO_GRANDE)
    tipo, opciones = parse_options_header(request.headers.get("content-type", ""))
    limite = opciones.get(b"boundary")
    if tipo != b"multipart/form-data" or not limite:
        raise ImagenInvalida("Mandá la imagen como multipart/form-data")
    archivo = ArchivoDelFormulario(campo, tamanio_maximo)
    parser = MultipartParser(
        limite,
        {
            "on_part_begin": archivo.al_empezar_parte,
            "on_header_field": archivo.al_leer_nombre_de_encabezado,
            "on_header_value": archivo.al_leer_valor_de_encabezado,
            "on_header_end": archivo.al_terminar_encabezado,
            "on_headers_finished": archivo.al_terminar_encabezados,
            "on_part_data": archivo.al_leer_datos,
        },
    )
    recibido = 0
    try:
        async for parte in request.stream():
            recibido += len(parte)
            if recibido > tope_del_cuerpo:
                raise ImagenDemasiadoGrande(DETALLE_DEMASIADO_GRANDE)
            parser.write(parte)
        parser.finalize()
    except MultipartParseError as error:
        raise ImagenInvalida("El formulario de la imagen está mal armado") from error
    if not archivo.encontrado:
        raise ImagenInvalida(f"Falta el campo '{campo}' con la imagen")
    return archivo.contenido()
```

`src/minutas/api/rutas_del_panel.py` (cambios):

```diff
@@ -4,7 +4,9 @@ La dependencia de la sesión se aplica a todo el router: ninguna ruta del panel
 olvidar. Toda escritura exige `If-Match` y responde la vista completa con el `ETag` nuevo.
 """
 
-from fastapi import APIRouter, Depends, Response
+from datetime import datetime
+
+from fastapi import APIRouter, Depends, Request, Response
 
 from minutas.api.dependencias import (
     AhoraInyectado,
@@ -22,8 +24,13 @@ from minutas.api.esquemas_del_panel import (
     PanelSuspendidoHttp,
     crear_panel_http,
 )
+from minutas.api.lectura_de_archivo import leer_archivo_del_formulario
 from minutas.api.version_http import VersionEsperada, poner_etag
+from minutas.composicion import CasosDeUso
+from minutas.identidad.aplicacion.sesion_del_panel import SesionDelPanel
+from minutas.locales.aplicacion.version_del_local import VersionDelLocal
 from minutas.locales.aplicacion.vista_del_panel import VistaDelPanel
+from minutas.locales.dominio.imagen import TAMANIO_MAXIMO_DE_IMAGEN, TipoDeImagen
 
 PREFIJO_DEL_PANEL = "/api/v1/panel"
 
@@ -117,3 +124,46 @@ async def reabrir(
 ) -> PanelRespondido:
     vista = await casos.reabrir.ejecutar(sesion.local_id, esperada, ahora)
     return responder(vista, response)
+
+
+async def subir_imagen(
+    tipo: TipoDeImagen,
+    request: Request,
+    sesion: SesionDelPanel,
+    esperada: VersionDelLocal,
+    casos: CasosDeUso,
+    ahora: datetime,
+) -> VistaDelPanel:
+    """La sesión y el formato de `If-Match` ya están validados (son dependencias). El caso de
+    uso compara la versión y la suspensión, y recién después lee el cuerpo."""
+
+    async def leer() -> bytes:
+        return await leer_archivo_del_formulario(request, "archivo", TAMANIO_MAXIMO_DE_IMAGEN)
+
+    return await casos.subir_imagen_del_local.ejecutar(sesion.local_id, esperada, tipo, leer, ahora)
+
+
+@router_del_panel.post("/local/logo")
+async def subir_logo(
+    request: Request,
+    sesion: SesionInyectada,
+    esperada: VersionEsperada,
+    casos: CasosInyectados,
+    ahora: AhoraInyectado,
+    response: Response,
+) -> PanelRespondido:
+    vista = await subir_imagen(TipoDeImagen.LOGO, request, sesion, esperada, casos, ahora)
+    return responder(vista, response)
+
+
+@router_del_panel.post("/local/portada")
+async def subir_portada(
+    request: Request,
+    sesion: SesionInyectada,
+    esperada: VersionEsperada,
+    casos: CasosInyectados,
+    ahora: AhoraInyectado,
+    response: Response,
+) -> PanelRespondido:
+    vista = await subir_imagen(TipoDeImagen.PORTADA, request, sesion, esperada, casos, ahora)
+    return responder(vista, response)
```

## Paso 4: Correr los tests y ver que pasan

Run: `uv run pytest tests/api/test_subida_de_imagenes.py -v && uv run ruff check && uv run ruff format --check && uv run mypy && uv run pytest`
Expected: PASS, ruff y mypy limpios, y la suite completa en `461 passed`

## Paso 5: Commit

```bash
git add src/minutas/api/lectura_de_archivo.py src/minutas/api/rutas_del_panel.py tests/api/test_subida_de_imagenes.py
git commit -m "feat(api): subida de imágenes leyendo el stream después de validar la sesión" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```
