"""Identificador del usuario."""

from dataclasses import dataclass

from minutas.compartido.dominio.identificador import Identificador


@dataclass(frozen=True, slots=True)
class UsuarioId(Identificador):
    """Identifica a un usuario de la plataforma."""
