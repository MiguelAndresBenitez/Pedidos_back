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
