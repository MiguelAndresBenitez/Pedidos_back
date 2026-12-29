import asyncio
import base64
import json
import time
from collections.abc import Callable, Mapping
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from cryptography.x509.oid import NameOID

from minutas.identidad.dominio.email import Email
from minutas.identidad.dominio.errores import ServicioDeGoogleNoDisponible, TokenInvalido
from minutas.identidad.dominio.identidad_verificada import IdentidadVerificada
from minutas.identidad.infraestructura.generador_de_tokens_seguro import GeneradorDeTokensSeguro
from minutas.identidad.infraestructura.verificador_de_google import (
    CertificadosDeGoogle,
    VerificadorDeGoogle,
    duracion_de_cache,
)

CLIENT_ID = "minutas.apps.googleusercontent.com"
KID = "clave-1"
NONCE = "a" * 64


def crear_clave_y_certificado() -> tuple[rsa.RSAPrivateKey, str]:
    """Un par RSA y un certificado autofirmado, como los que publica Google."""
    clave = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    nombre = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "prueba")])
    ahora = datetime.now(UTC)
    certificado = (
        x509.CertificateBuilder()
        .subject_name(nombre)
        .issuer_name(nombre)
        .public_key(clave.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(ahora - timedelta(days=1))
        .not_valid_after(ahora + timedelta(days=1))
        .sign(clave, hashes.SHA256())
    )
    return clave, certificado.public_bytes(serialization.Encoding.PEM).decode()


PRIVADA, CERTIFICADO = crear_clave_y_certificado()
OTRA_PRIVADA, _ = crear_clave_y_certificado()


class CertificadosFijos:
    def __init__(self) -> None:
        self.renovaciones = 0

    async def obtener(self) -> Mapping[str, str]:
        return {KID: CERTIFICADO}

    async def renovar(self) -> Mapping[str, str]:
        self.renovaciones += 1
        return {KID: CERTIFICADO}


def base64url(contenido: bytes) -> str:
    return base64.urlsafe_b64encode(contenido).rstrip(b"=").decode()


def firmar(
    privada: rsa.RSAPrivateKey = PRIVADA,
    sin: tuple[str, ...] = (),
    kid_cabecera: str = KID,
    **cambios: Any,
) -> str:
    """Un JWT RS256 como los ID tokens de Google, firmado con la clave del test."""
    ahora = int(time.time())
    datos = {
        "iss": "https://accounts.google.com",
        "aud": CLIENT_ID,
        "sub": "1234567890",
        "email": "Ana@Ejemplo.com",
        "email_verified": True,
        "nonce": NONCE,
        "iat": ahora,
        "exp": ahora + 3600,
        **cambios,
    }
    datos = {clave: valor for clave, valor in datos.items() if clave not in sin}
    cabecera = {"alg": "RS256", "typ": "JWT", "kid": kid_cabecera}
    partes = [base64url(json.dumps(parte).encode()) for parte in (cabecera, datos)]
    a_firmar = ".".join(partes).encode()
    firma = privada.sign(a_firmar, padding.PKCS1v15(), hashes.SHA256())
    return f"{a_firmar.decode()}.{base64url(firma)}"


@pytest.fixture
def verificador() -> VerificadorDeGoogle:
    return VerificadorDeGoogle(CLIENT_ID, CertificadosFijos())


async def test_verificar_token_valido_devuelve_sub_y_email(
    verificador: VerificadorDeGoogle,
) -> None:
    identidad = await verificador.verificar(firmar(), NONCE)
    assert identidad == IdentidadVerificada("1234567890", Email("ana@ejemplo.com"))


@pytest.mark.parametrize(
    "token",
    [
        pytest.param(firmar(OTRA_PRIVADA), id="firma ajena"),
        pytest.param(firmar(aud="otra-app"), id="otra audiencia"),
        pytest.param(firmar(iss="https://otro.com"), id="otro emisor"),
        pytest.param(firmar(exp=int(time.time()) - 60), id="vencido"),
        pytest.param(firmar(email_verified=False), id="email sin verificar"),
        pytest.param(firmar(email="no es un email"), id="email inválido"),
        pytest.param(firmar(email=["ana@ejemplo.com"]), id="email que no es texto"),
        pytest.param(firmar(sin=("sub",)), id="sin sub"),
        pytest.param(firmar(sin=("email",)), id="sin email"),
        pytest.param(firmar(sin=("nonce",)), id="sin nonce"),
        pytest.param(firmar(nonce="b" * 64), id="otro nonce"),
        pytest.param(firmar(nonce=123), id="nonce que no es texto"),
        pytest.param(firmar(sub=123), id="sub que no es texto"),
        pytest.param(firmar(sub=""), id="sub vacío"),
        pytest.param("no-es-un-jwt", id="basura"),
    ],
)
async def test_verificar_token_invalido_falla(verificador: VerificadorDeGoogle, token: str) -> None:
    with pytest.raises(TokenInvalido):
        await verificador.verificar(token, NONCE)


async def test_verificar_sin_nonce_esperado_falla_aunque_el_token_no_traiga_nonce(
    verificador: VerificadorDeGoogle,
) -> None:
    with pytest.raises(TokenInvalido):
        await verificador.verificar(firmar(sin=("nonce",)), "")


def test_duracion_de_cache_sale_de_max_age() -> None:
    assert duracion_de_cache({"cache-control": "public, max-age=19876, must-revalidate"}) == 19876
    assert duracion_de_cache({}) == 3600


def cliente_de_google(manejador: Callable[[httpx.Request], httpx.Response]) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.MockTransport(manejador))


async def test_certificados_de_google_se_descargan_una_vez_mientras_dura_la_cache() -> None:
    pedidos: list[httpx.Request] = []

    def manejador(pedido: httpx.Request) -> httpx.Response:
        pedidos.append(pedido)
        return httpx.Response(
            200, json={KID: CERTIFICADO}, headers={"Cache-Control": "public, max-age=600"}
        )

    certificados = CertificadosDeGoogle(cliente_de_google(manejador))
    await asyncio.gather(*(certificados.obtener() for _ in range(5)))

    assert len(pedidos) == 1


async def test_certificados_de_google_sin_respuesta_es_503_sin_reintentar_en_cada_login() -> None:
    pedidos: list[httpx.Request] = []

    def manejador(pedido: httpx.Request) -> httpx.Response:
        pedidos.append(pedido)
        raise httpx.ConnectError("sin red", request=pedido)

    certificados = CertificadosDeGoogle(cliente_de_google(manejador))
    for _ in range(3):
        with pytest.raises(ServicioDeGoogleNoDisponible):
            await certificados.obtener()

    assert len(pedidos) == 1


@pytest.mark.parametrize("cuerpo", [b"", b"[]", b"{}", b'{"clave": 1}'])
async def test_certificados_de_google_con_una_respuesta_rota_es_503(cuerpo: bytes) -> None:
    def manejador(pedido: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=cuerpo)

    with pytest.raises(ServicioDeGoogleNoDisponible):
        await CertificadosDeGoogle(cliente_de_google(manejador)).obtener()


async def test_verificar_con_un_kid_desconocido_renueva_las_claves() -> None:
    fuente = CertificadosFijos()
    verificador = VerificadorDeGoogle(CLIENT_ID, fuente)

    with pytest.raises(TokenInvalido):
        await verificador.verificar(firmar(OTRA_PRIVADA, kid_cabecera="otra-clave"), NONCE)

    assert fuente.renovaciones == 1


async def test_certificados_de_google_sin_respuesta_usa_los_que_tenia() -> None:
    respuestas = iter(
        [httpx.Response(200, json={KID: CERTIFICADO}, headers={"Cache-Control": "max-age=0"})]
    )

    def manejador(pedido: httpx.Request) -> httpx.Response:
        return next(respuestas, httpx.Response(503))

    certificados = CertificadosDeGoogle(cliente_de_google(manejador))
    await certificados.obtener()

    assert await certificados.obtener() == {KID: CERTIFICADO}


def test_generador_de_tokens_seguro_da_256_bits_distintos() -> None:
    generador = GeneradorDeTokensSeguro()
    uno, otro = generador.generar(), generador.generar()

    assert uno != otro
    assert len(uno.valor) == 43


async def test_renovar_los_certificados_va_a_google_como_mucho_una_vez_por_minuto() -> None:
    pedidos: list[httpx.Request] = []

    def manejador(pedido: httpx.Request) -> httpx.Response:
        pedidos.append(pedido)
        return httpx.Response(200, json={KID: CERTIFICADO})

    certificados = CertificadosDeGoogle(cliente_de_google(manejador))
    await certificados.obtener()
    await certificados.renovar()
    await certificados.renovar()

    assert len(pedidos) == 1
