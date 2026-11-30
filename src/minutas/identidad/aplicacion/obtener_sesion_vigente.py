"""Cada solicitud del panel: sesión vigente, membresía y rol, en una sola transacción."""

from datetime import datetime

from minutas.identidad.aplicacion.sesion_del_panel import SesionDelPanel
from minutas.identidad.aplicacion.unidades_de_trabajo import FabricaDeUnidadesDeIdentidad
from minutas.identidad.dominio.errores import SesionRequerida
from minutas.identidad.dominio.membresia import habilitar
from minutas.identidad.dominio.sesion import PoliticaDeSesiones
from minutas.identidad.dominio.token import Token


class ObtenerSesionVigente:
    def __init__(
        self, crear_unidad: FabricaDeUnidadesDeIdentidad, politica: PoliticaDeSesiones
    ) -> None:
        self._crear_unidad = crear_unidad
        self._politica = politica

    async def ejecutar(self, token: Token, ahora: datetime) -> SesionDelPanel:
        """Sin sesión, vencida o revocada: `SesionRequerida` (401). Sin membresía o sin un rol
        que administre: `UsuarioNoHabilitado` (403), el mismo error del login."""
        async with self._crear_unidad() as unidad:
            sesion = await unidad.sesiones.buscar_por_hash(token.hash())
            if sesion is None:
                raise SesionRequerida()
            sesion.asegurar_vigente(ahora, self._politica)
            membresia = habilitar(await unidad.membresias.obtener_por_usuario(sesion.usuario_id))
            usuario = await unidad.usuarios.obtener_por_id(sesion.usuario_id)
            if usuario is None:  # La FK de `sesiones` lo impide; el guard es para el tipo.
                raise SesionRequerida()
            usada = sesion.registrar_uso(ahora)
            if usada != sesion:
                await unidad.sesiones.guardar_uso(usada)
                await unidad.confirmar()
        return SesionDelPanel.de(usuario, membresia)
