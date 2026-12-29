"""Adaptador del generador de tokens: 256 bits del generador seguro del sistema."""

import secrets

from minutas.identidad.dominio.token import Token

BYTES_DEL_TOKEN = 32


class GeneradorDeTokensSeguro:
    def generar(self) -> Token:
        return Token(secrets.token_urlsafe(BYTES_DEL_TOKEN))
