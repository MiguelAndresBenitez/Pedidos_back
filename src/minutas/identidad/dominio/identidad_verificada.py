"""Lo que el proveedor de identidad garantiza de quien inicia sesión."""

from dataclasses import dataclass

from minutas.identidad.dominio.email import Email


@dataclass(frozen=True, slots=True)
class IdentidadVerificada:
    """`sub` es el id estable de la cuenta de Google; el email puede cambiar."""

    sub: str
    email: Email
