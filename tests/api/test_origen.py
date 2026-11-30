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
