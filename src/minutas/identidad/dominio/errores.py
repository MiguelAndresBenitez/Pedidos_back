"""Errores del contexto Identidad."""

from minutas.compartido.dominio.errores import (
    AccesoDenegado,
    Conflicto,
    NoAutenticado,
    NoEncontrado,
    ReglaDeNegocioIncumplida,
    ServicioNoDisponible,
)


class TokenInvalido(NoAutenticado):
    codigo = "token_invalido"


class SesionRequerida(NoAutenticado):
    codigo = "sesion_requerida"

    def __init__(self, mensaje: str = "Iniciá sesión para continuar") -> None:
        super().__init__(mensaje)


class UsuarioNoHabilitado(AccesoDenegado):
    """Siempre el mismo mensaje: no se puede averiguar quién está dado de alta."""

    codigo = "usuario_no_habilitado"

    def __init__(self) -> None:
        super().__init__("Tu cuenta no está habilitada para entrar")


class EmailInvalido(ReglaDeNegocioIncumplida):
    codigo = "email_invalido"


class AdminYaInvitado(Conflicto):
    codigo = "admin_ya_invitado"


class UsuarioNoEncontrado(NoEncontrado):
    codigo = "usuario_no_encontrado"


class EmailRepetido(Conflicto):
    """Varios usuarios vinculados comparten el email: la consola pide el id."""

    codigo = "email_repetido"


class ServicioDeGoogleNoDisponible(ServicioNoDisponible):
    codigo = "servicio_de_google_no_disponible"
