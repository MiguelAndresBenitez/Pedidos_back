"""Email de un usuario: siempre en minúsculas, así se compara sin sorpresas."""

import re
from dataclasses import dataclass
from typing import Self

from minutas.identidad.dominio.errores import EmailInvalido

PATRON_DE_EMAIL = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")
LARGO_MAXIMO_DE_EMAIL = 254


@dataclass(frozen=True, slots=True)
class Email:
    valor: str

    def __post_init__(self) -> None:
        if (
            not PATRON_DE_EMAIL.fullmatch(self.valor)
            or self.valor != self.valor.lower()
            or len(self.valor) > LARGO_MAXIMO_DE_EMAIL
        ):
            raise EmailInvalido(f"'{self.valor}' no es un email válido")

    @classmethod
    def desde_texto(cls, texto: str) -> Self:
        """Acepta mayúsculas y espacios alrededor, como lo escribe una persona."""
        return cls(texto.strip().lower())

    def __str__(self) -> str:
        return self.valor
