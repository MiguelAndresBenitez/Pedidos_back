"""Puerto con el que Identidad pregunta por un local sin importar el contexto Locales."""

from typing import Protocol

from minutas.compartido.dominio.local_id import LocalId


class LocalesDeLaPlataforma(Protocol):
    async def obtener_local_id_por_slug(self, slug: str) -> LocalId:
        """Lanza un `NoEncontrado` si no hay un local con ese slug."""
        ...
