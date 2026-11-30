"""Puerto del proveedor de identidad (Google)."""

from typing import Protocol

from minutas.identidad.dominio.identidad_verificada import IdentidadVerificada


class VerificadorDeIdentidad(Protocol):
    async def verificar(self, credencial: str, nonce_esperado: str) -> IdentidadVerificada:
        """Lanza `TokenInvalido` si la credencial no es válida para esta app o trae otro
        `nonce`, y `ServicioDeGoogleNoDisponible` si no se puede verificar ahora."""
        ...
