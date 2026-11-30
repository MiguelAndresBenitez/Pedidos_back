"""La versión del local en HTTP: `ETag` en las respuestas, `If-Match` en las escrituras."""

import re
from typing import Annotated

from fastapi import Depends, Request, Response

from minutas.compartido.dominio.errores import PrecondicionRequerida
from minutas.locales.aplicacion.version_del_local import VersionDelLocal

# Un ETag con la versión: `"3"`. No es un hash del cuerpo, es la versión del local, así que se
# acepta también el débil (`W/"3"`) en que un proxy que comprime convierte al fuerte.
PATRON_DE_ETAG = re.compile(r'(?:W/)?"([0-9]{1,9})"')


class VersionRequerida(PrecondicionRequerida):
    """Una escritura del panel sin `If-Match`: no se sabe sobre qué versión se editó.

    Vive en el borde HTTP: la versión no es parte del agregado y solo la API la exige.
    """

    codigo = "version_requerida"


def poner_etag(response: Response, version: VersionDelLocal) -> None:
    response.headers["ETag"] = f'"{version}"'


def leer_if_match(request: Request) -> VersionDelLocal:
    """Sin `If-Match`, o con un valor que no es una versión: 428 `version_requerida`."""
    encontrado = PATRON_DE_ETAG.fullmatch(request.headers.get("if-match", "").strip())
    if encontrado is None:
        raise VersionRequerida(
            'Mandá la versión del local que estás editando en If-Match (por ejemplo "3")'
        )
    return VersionDelLocal(int(encontrado.group(1)))


VersionEsperada = Annotated[VersionDelLocal, Depends(leer_if_match)]
