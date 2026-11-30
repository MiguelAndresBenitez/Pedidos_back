"""Antes del botón de Google: un secreto para la cookie y su hash como `nonce`."""

from minutas.identidad.aplicacion.generador_de_tokens import GeneradorDeTokens
from minutas.identidad.aplicacion.nonce_de_login import NonceDeLogin


class CrearNonceDeLogin:
    def __init__(self, generador: GeneradorDeTokens) -> None:
        self._generador = generador

    def ejecutar(self) -> NonceDeLogin:
        return NonceDeLogin(self._generador.generar())
