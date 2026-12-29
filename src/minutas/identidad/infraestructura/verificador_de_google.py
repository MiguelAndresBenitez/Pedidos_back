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
            return IdentidadVerificada(sub=sub_de(datos), email=Email.desde_texto(datos["email"]))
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


def sub_de(datos: Mapping[str, Any]) -> str:
    """El `sub` debe ser un texto no vacío: no se convierte nada a la fuerza."""
    sub = datos["sub"]
    if not isinstance(sub, str) or not sub:
        raise TypeError("El sub no es un texto")
    return sub


def asegurar_emitido_por_google(datos: Mapping[str, Any]) -> None:
    if datos.get("iss") not in EMISORES_DE_GOOGLE:
        raise TokenInvalido("La credencial no la emitió Google")


def asegurar_email_verificado(datos: Mapping[str, Any]) -> None:
    """`google-auth` no lo chequea: una cuenta con el email sin verificar no entra."""
    if datos.get("email_verified") is not True:
        raise TokenInvalido("La cuenta de Google no tiene el email verificado")


def asegurar_nonce(datos: Mapping[str, Any], esperado: str) -> None:
    """En tiempo constante: el `nonce` ata la credencial al navegador que pidió el login."""
    if not esperado:
        raise TokenInvalido("Falta el nonce esperado del inicio de sesión")
    recibido = datos.get("nonce")
    if not isinstance(recibido, str) or not hmac.compare_digest(
        recibido.encode(), esperado.encode()
    ):
        raise TokenInvalido("La credencial no corresponde a este inicio de sesión")
