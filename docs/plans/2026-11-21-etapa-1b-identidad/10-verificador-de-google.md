# Tarea 10: Verificador de Google con nonce y generador de tokens

**Archivos:**
- Crear: `src/minutas/identidad/infraestructura/generador_de_tokens_seguro.py`
- Crear: `src/minutas/identidad/infraestructura/verificador_de_google.py`
- Test: `tests/unitarios/identidad/test_verificador_de_google.py`

---

## Decisiones de diseño

**¿Qué verifica?** Firma, audiencia, emisor y vencimiento (con 10 segundos de tolerancia), `email_verified` (la librería no lo chequea) y el `nonce`, comparado en tiempo constante (`hmac.compare_digest`). Sin `nonce` o con otro valor es `TokenInvalido`.

**Ningún error de `google-auth` sale como 500:** un token malformado, vencido, con firma inválida, sin `sub` o con un email inválido (o que no es texto) es `TokenInvalido` (401); si no hay claves para verificar, `ServicioDeGoogleNoDisponible` (503).

**Las claves públicas (`CertificadosDeGoogle`):**
- Se descargan con `httpx` y se guardan lo que indica `Cache-Control`; una sola descarga a la vez (`asyncio.Lock`).
- Una respuesta que no es un objeto no vacío de `kid` a PEM cuenta como falla, igual que un error de red.
- Ante una falla, se sigue con las claves que había y se reintenta en un minuto; sin ninguna, el login falla rápido durante 10 segundos en lugar de esperar a Google en cada intento.
- Un `kid` desconocido (Google rotó las claves) fuerza una renovación, como mucho una por minuto.
- El diseño sugiere `CacheControl` sobre `requests`; esto cumple lo mismo sin sumar `requests`, y los tests inyectan sus propias claves sin red.

**La verificación RSA corre en un hilo aparte** (`asyncio.to_thread`).

**`GeneradorDeTokensSeguro`:** `secrets.token_urlsafe(32)`, 256 bits.

---

## Paso 1: Escribir el test que falla

`tests/unitarios/identidad/test_verificador_de_google.py`:

```python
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
        pytest.param("no-es-un-jwt", id="basura"),
    ],
)
async def test_verificar_token_invalido_falla(verificador: VerificadorDeGoogle, token: str) -> None:
    with pytest.raises(TokenInvalido):
        await verificador.verificar(token, NONCE)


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
```

## Paso 2: Correr el test y ver que falla

Run: `uv run pytest tests/unitarios/identidad/test_verificador_de_google.py -v`
Expected: FAIL con `ModuleNotFoundError: No module named 'minutas.identidad.infraestructura.generador_de_tokens_seguro'`

## Paso 3: Implementación

`src/minutas/identidad/infraestructura/generador_de_tokens_seguro.py`:

```python
"""Adaptador del generador de tokens: 256 bits del generador seguro del sistema."""

import secrets

from minutas.identidad.dominio.token import Token

BYTES_DEL_TOKEN = 32


class GeneradorDeTokensSeguro:
    def generar(self) -> Token:
        return Token(secrets.token_urlsafe(BYTES_DEL_TOKEN))
```

`src/minutas/identidad/infraestructura/verificador_de_google.py`:

```python
"""Verifica el ID token del botón de Google con `google-auth`, atado al `nonce` del login."""

import asyncio
import base64
import hmac
import json
import re
import time
from collections.abc import Mapping
from typing import Any, Protocol

import httpx
import structlog
from google.auth import jwt

from minutas.identidad.dominio.email import Email
from minutas.identidad.dominio.errores import (
    EmailInvalido,
    ServicioDeGoogleNoDisponible,
    TokenInvalido,
)
from minutas.identidad.dominio.identidad_verificada import IdentidadVerificada

URL_DE_CERTIFICADOS = "https://www.googleapis.com/oauth2/v1/certs"
EMISORES_DE_GOOGLE = frozenset({"accounts.google.com", "https://accounts.google.com"})
TOLERANCIA_DE_RELOJ_EN_SEGUNDOS = 10
DURACION_DE_CACHE_POR_DEFECTO = 3600
REINTENTO_EN_SEGUNDOS = 60
ESPERA_SIN_CERTIFICADOS = 10
PATRON_DE_MAX_AGE = re.compile(r"max-age=(\d+)")


class FuenteDeCertificados(Protocol):
    async def obtener(self) -> Mapping[str, str]:
        """Certificados públicos por `kid`, en PEM."""
        ...

    async def renovar(self) -> Mapping[str, str]:
        """Ante un `kid` desconocido (Google rotó las claves): renueva, como mucho una vez
        por minuto, y devuelve los que haya."""
        ...


class CertificadosDeGoogle:
    """Descarga los certificados y los guarda el tiempo que indica `Cache-Control`.

    - Una sola descarga a la vez (`asyncio.Lock`).
    - Si Google no responde, o responde algo que no son certificados, sigue con los que ya
      tenía y reintenta en un minuto. Sin ninguno, `ServicioDeGoogleNoDisponible` (503), y
      durante unos segundos falla sin volver a esperar a Google en cada login.
    """

    def __init__(self, cliente: httpx.AsyncClient) -> None:
        self._cliente = cliente
        self._certificados: dict[str, str] = {}
        self._vencen_en = 0.0
        self._ultima_renovacion = -float(REINTENTO_EN_SEGUNDOS)
        self._candado = asyncio.Lock()

    async def obtener(self) -> Mapping[str, str]:
        async with self._candado:
            if time.monotonic() >= self._vencen_en:
                await self._renovar()
            return self._disponibles()

    async def renovar(self) -> Mapping[str, str]:
        async with self._candado:
            if time.monotonic() - self._ultima_renovacion >= REINTENTO_EN_SEGUNDOS:
                await self._renovar()
            return self._disponibles()

    def _disponibles(self) -> Mapping[str, str]:
        if not self._certificados:
            raise ServicioDeGoogleNoDisponible(
                "No se pudo verificar la cuenta de Google: probá en un rato"
            )
        return self._certificados

    async def _renovar(self) -> None:
        self._ultima_renovacion = time.monotonic()
        try:
            respuesta = await self._cliente.get(URL_DE_CERTIFICADOS)
            respuesta.raise_for_status()
            certificados = certificados_validos(respuesta.json())
        except (httpx.HTTPError, ValueError):
            structlog.get_logger().warning("certificados_de_google_no_disponibles")
            espera = REINTENTO_EN_SEGUNDOS if self._certificados else ESPERA_SIN_CERTIFICADOS
            self._vencen_en = time.monotonic() + espera
            return
        self._certificados = certificados
        self._vencen_en = time.monotonic() + duracion_de_cache(respuesta.headers)


def certificados_validos(contenido: object) -> dict[str, str]:
    """Lanza `ValueError` si la respuesta no es un objeto no vacío de `kid` a PEM."""
    if not isinstance(contenido, dict) or not contenido:
        raise ValueError("La respuesta de Google no trae certificados")
    if not all(isinstance(k, str) and isinstance(v, str) for k, v in contenido.items()):
        raise ValueError("La respuesta de Google no trae certificados")
    return dict(contenido)


def duracion_de_cache(cabeceras: Mapping[str, str]) -> int:
    encontrado = PATRON_DE_MAX_AGE.search(cabeceras.get("cache-control", ""))
    return int(encontrado.group(1)) if encontrado else DURACION_DE_CACHE_POR_DEFECTO


class VerificadorDeGoogle:
    def __init__(self, client_id: str, certificados: FuenteDeCertificados) -> None:
        self._client_id = client_id
        self._certificados = certificados

    async def verificar(self, credencial: str, nonce_esperado: str) -> IdentidadVerificada:
        """Ningún error de `google-auth` sale como 500: todo es `TokenInvalido` o 503."""
        certificados = await self._certificados.obtener()
        if kid_de(credencial) not in certificados:
            certificados = await self._certificados.renovar()
        try:
            datos: Mapping[str, Any] = await asyncio.to_thread(
                jwt.decode,
                credencial,
                certs=dict(certificados),
                audience=self._client_id,
                clock_skew_in_seconds=TOLERANCIA_DE_RELOJ_EN_SEGUNDOS,
            )
        except ValueError as error:
            raise TokenInvalido("La credencial de Google no es válida") from error
        asegurar_emitido_por_google(datos)
        asegurar_email_verificado(datos)
        asegurar_nonce(datos, nonce_esperado)
        try:
            return IdentidadVerificada(
                sub=str(datos["sub"]), email=Email.desde_texto(datos["email"])
            )
        except (KeyError, TypeError, AttributeError, EmailInvalido) as error:
            raise TokenInvalido("La credencial de Google no trae una cuenta válida") from error


def kid_de(credencial: str) -> str | None:
    """El `kid` de la cabecera, sin verificar: solo decide si hace falta renovar las claves."""
    try:
        cabecera = json.loads(base64.urlsafe_b64decode(credencial.split(".")[0] + "=="))
    except ValueError:
        return None
    kid = cabecera.get("kid") if isinstance(cabecera, dict) else None
    return kid if isinstance(kid, str) else None


def asegurar_emitido_por_google(datos: Mapping[str, Any]) -> None:
    if datos.get("iss") not in EMISORES_DE_GOOGLE:
        raise TokenInvalido("La credencial no la emitió Google")


def asegurar_email_verificado(datos: Mapping[str, Any]) -> None:
    """`google-auth` no lo chequea: una cuenta con el email sin verificar no entra."""
    if datos.get("email_verified") is not True:
        raise TokenInvalido("La cuenta de Google no tiene el email verificado")


def asegurar_nonce(datos: Mapping[str, Any], esperado: str) -> None:
    """En tiempo constante: el `nonce` ata la credencial al navegador que pidió el login."""
    recibido = str(datos.get("nonce", ""))
    if not hmac.compare_digest(recibido.encode(), esperado.encode()):
        raise TokenInvalido("La credencial no corresponde a este inicio de sesión")
```

## Paso 4: Correr los tests y ver que pasan

Run: `uv run pytest tests/unitarios/identidad/test_verificador_de_google.py -v && uv run ruff check && uv run ruff format --check && uv run mypy && uv run pytest`
Expected: PASS, ruff y mypy limpios, y la suite completa en `405 passed`

## Paso 5: Commit

```bash
git add src/minutas/identidad/infraestructura/generador_de_tokens_seguro.py src/minutas/identidad/infraestructura/verificador_de_google.py tests/unitarios/identidad/test_verificador_de_google.py
git commit -m "feat(identidad): verificador de google con nonce y generador de tokens" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```
