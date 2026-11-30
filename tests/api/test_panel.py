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


async def test_escribir_con_un_etag_debil_funciona_como_el_fuerte(
    admin: httpx.AsyncClient,
) -> None:
    # Un proxy que comprime (nginx con gzip) debilita el ETag: `W/"0"` es la misma versión.
    respuesta = await admin.put(
        "/api/v1/panel/local/datos", json=DATOS, headers={"If-Match": 'W/"0"'}
    )

    assert respuesta.status_code == HTTPStatus.OK
    assert respuesta.headers["etag"] == '"1"'


@pytest.mark.parametrize("valor", ["abc", "*", '"0", "1"', "W/abc"])
async def test_escribir_con_un_if_match_que_no_es_una_version_responde_428(
    admin: httpx.AsyncClient, valor: str
) -> None:
    respuesta = await admin.put(
        "/api/v1/panel/local/datos", json=DATOS, headers={"If-Match": valor}
    )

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
