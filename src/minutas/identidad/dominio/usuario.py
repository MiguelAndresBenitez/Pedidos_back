"""Usuario de la plataforma: pendiente hasta su primer login, después vinculado a Google.

El `sub` es el identificador permanente de la cuenta de Google; el email puede cambiar o
pasar a otra persona, así que solo identifica a un usuario mientras está pendiente.
"""

from dataclasses import dataclass, replace

from minutas.identidad.dominio.email import Email
from minutas.identidad.dominio.errores import UsuarioNoHabilitado
from minutas.identidad.dominio.identidad_verificada import IdentidadVerificada
from minutas.identidad.dominio.usuario_id import UsuarioId


@dataclass(frozen=True, slots=True, kw_only=True)
class UsuarioSinVincular:
    """Invitado por el owner, todavía no entró: se lo reconoce por el email."""

    id: UsuarioId
    email: Email

    def ingresar_con(self, identidad: IdentidadVerificada) -> "UsuarioVinculado":
        """El primer login guarda el `sub`: desde ahí, la cuenta queda vinculada."""
        if identidad.email != self.email:
            raise UsuarioNoHabilitado()
        return UsuarioVinculado(id=self.id, email=identidad.email, sub=identidad.sub)


@dataclass(frozen=True, slots=True, kw_only=True)
class UsuarioVinculado:
    """Ya entró con Google: se lo reconoce por el `sub`, aunque cambie el email."""

    id: UsuarioId
    email: Email
    sub: str

    def ingresar_con(self, identidad: IdentidadVerificada) -> "UsuarioVinculado":
        """Si el email cambió en Google, se actualiza: entre vinculados no es único."""
        if identidad.sub != self.sub:
            raise UsuarioNoHabilitado()
        return replace(self, email=identidad.email)


type Usuario = UsuarioSinVincular | UsuarioVinculado


def invitar_usuario(email: Email) -> UsuarioSinVincular:
    return UsuarioSinVincular(id=UsuarioId.generar(), email=email)
