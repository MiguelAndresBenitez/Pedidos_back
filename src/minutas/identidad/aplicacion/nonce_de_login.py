"""El nonce del login: ata la credencial de Google al navegador que pidió iniciar sesión."""

from dataclasses import dataclass

from minutas.identidad.dominio.token import Token


@dataclass(frozen=True, slots=True)
class NonceDeLogin:
    """El secreto va a la cookie; su SHA-256, el `nonce`, al botón de Google."""

    secreto: Token

    @property
    def nonce(self) -> str:
        return self.secreto.hash()
