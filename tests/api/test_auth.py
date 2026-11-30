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
