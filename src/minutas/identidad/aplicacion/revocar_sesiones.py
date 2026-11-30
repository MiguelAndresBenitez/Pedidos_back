"""Caso de uso del owner: cierra todas las sesiones de un usuario."""

from dataclasses import dataclass

from minutas.identidad.aplicacion.unidades_de_trabajo import FabricaDeUnidadesDeIdentidad
from minutas.identidad.dominio.email import Email
from minutas.identidad.dominio.errores import EmailRepetido, UsuarioNoEncontrado
from minutas.identidad.dominio.usuario_id import UsuarioId


@dataclass(frozen=True, slots=True)
class SesionesRevocadas:
    """El id (no es un dato personal) queda en el log de la consola; el email, no."""

    usuario_id: UsuarioId
    cantidad: int


class RevocarSesiones:
    def __init__(self, crear_unidad: FabricaDeUnidadesDeIdentidad) -> None:
        self._crear_unidad = crear_unidad

    async def ejecutar_por_email(self, email: Email) -> SesionesRevocadas:
        """Si varios usuarios vinculados comparten el email, pide el id."""
        async with self._crear_unidad() as unidad:
            usuarios = await unidad.usuarios.listar_por_email(email)
            if not usuarios:
                raise UsuarioNoEncontrado(f"No hay un usuario con el email {email}")
            if len(usuarios) > 1:
                ids = ", ".join(str(usuario.id) for usuario in usuarios)
                raise EmailRepetido(f"Varios usuarios tienen ese email; indicá el id: {ids}")
            usuario_id = usuarios[0].id
            cantidad = await unidad.sesiones.eliminar_de_usuario(usuario_id)
            await unidad.confirmar()
        return SesionesRevocadas(usuario_id, cantidad)

    async def ejecutar_por_id(self, usuario_id: UsuarioId) -> SesionesRevocadas:
        async with self._crear_unidad() as unidad:
            if await unidad.usuarios.obtener_por_id(usuario_id) is None:
                raise UsuarioNoEncontrado(f"No hay un usuario con el id {usuario_id}")
            cantidad = await unidad.sesiones.eliminar_de_usuario(usuario_id)
            await unidad.confirmar()
        return SesionesRevocadas(usuario_id, cantidad)
