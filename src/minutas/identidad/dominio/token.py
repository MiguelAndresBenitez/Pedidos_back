"""Un secreto que viaja solo en una cookie: la sesión o el del nonce del login."""

import hashlib
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Token:
    """Nunca se guarda ni se registra: a la base va su hash, y su `repr` lo oculta."""

    valor: str

    def hash(self) -> str:
        """SHA-256 en hexadecimal."""
        return hashlib.sha256(self.valor.encode()).hexdigest()

    def __repr__(self) -> str:
        return "Token(***)"
