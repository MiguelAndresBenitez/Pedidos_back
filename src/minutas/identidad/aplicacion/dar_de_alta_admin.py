"""Caso de uso del owner: invita a un email como admin de un local."""

from minutas.identidad.aplicacion.locales_de_la_plataforma import LocalesDeLaPlataforma
from minutas.identidad.aplicacion.unidades_de_trabajo import FabricaDeUnidadesDelAltaDeAdmin
from minutas.identidad.dominio.email import Email
from minutas.identidad.dominio.membresia import Membresia
from minutas.identidad.dominio.usuario import invitar_usuario


class DarDeAltaAdmin:
    def __init__(
        self, locales: LocalesDeLaPlataforma, crear_unidad: FabricaDeUnidadesDelAltaDeAdmin
    ) -> None:
        self._locales = locales
        self._crear_unidad = crear_unidad

    async def ejecutar(self, slug: str, email: Email) -> Membresia:
        """Usuario pendiente y membresía en una sola transacción: o quedan los dos, o ninguno.

        Lanza `AdminYaInvitado` si ya hay un pendiente con ese email. Un email que ya tiene
        un usuario vinculado sí se puede invitar: la dirección pudo pasar a otra persona.
        """
        local_id = await self._locales.obtener_local_id_por_slug(slug)
        usuario = invitar_usuario(email)
        membresia = Membresia(usuario.id, local_id)
        async with self._crear_unidad(local_id) as unidad:
            await unidad.usuarios.agregar(usuario)
            await unidad.membresias.agregar(membresia)
            await unidad.confirmar()
        return membresia
