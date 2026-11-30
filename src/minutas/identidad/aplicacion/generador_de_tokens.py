"""Puerto que genera los secretos de las cookies; los tests inyectan uno fijo."""

from typing import Protocol

from minutas.identidad.dominio.token import Token


class GeneradorDeTokens(Protocol):
    def generar(self) -> Token: ...
