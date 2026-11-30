"""La versión del local que el panel tenía al editar (`ETag` / `If-Match`).

No es parte del agregado: la lleva el repositorio, que la compara al leer y al guardar.
"""

from dataclasses import dataclass


@dataclass(frozen=True, slots=True, order=True)
class VersionDelLocal:
    valor: int

    def __post_init__(self) -> None:
        if self.valor < 0:
            raise ValueError(f"Una versión no puede ser negativa: {self.valor}")

    def __str__(self) -> str:
        return str(self.valor)
