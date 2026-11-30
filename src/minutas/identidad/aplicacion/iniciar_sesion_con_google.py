"""Login con Google: verifica la credencial atada al nonce y crea la sesión."""

from datetime import datetime

from minutas.identidad.aplicacion.generador_de_tokens import GeneradorDeTokens
from minutas.identidad.aplicacion.sesion_del_panel import InicioDeSesion, SesionDelPanel
from minutas.identidad.aplicacion.unidades_de_trabajo import FabricaDeUnidadesDeIdentidad
from minutas.identidad.aplicacion.verificador_de_identidad import VerificadorDeIdentidad
from minutas.identidad.dominio.errores import TokenInvalido, UsuarioNoHabilitado
from minutas.identidad.dominio.membresia import habilitar
from minutas.identidad.dominio.sesion import PoliticaDeSesiones, Sesion
from minutas.identidad.dominio.token import Token


class IniciarSesionConGoogle:
    def __init__(
        self,
        verificador: VerificadorDeIdentidad,
        generador: GeneradorDeTokens,
        crear_unidad: FabricaDeUnidadesDeIdentidad,
        politica: PoliticaDeSesiones,
    ) -> None:
        self._verificador = verificador
        self._generador = generador
        self._crear_unidad = crear_unidad
        self._politica = politica

    async def ejecutar(
        self,
        credencial: str,
        secreto_del_nonce: Token | None,
        ahora: datetime,
        ip: str | None = None,
        user_agent: str | None = None,
        token_anterior: Token | None = None,
    ) -> InicioDeSesion:
        """`token_anterior`: la sesión que el navegador traía, si traía; se cierra al rotar."""
        if secreto_del_nonce is None:
            raise TokenInvalido("Falta el nonce del login: volvé a intentar")
        identidad = await self._verificador.verificar(credencial, secreto_del_nonce.hash())
        async with self._crear_unidad() as unidad:
            encontrado = await unidad.usuarios.obtener_por_identidad(identidad)
            if encontrado is None:
                raise UsuarioNoHabilitado()
            usuario = encontrado.ingresar_con(identidad)
            membresia = habilitar(await unidad.membresias.obtener_por_usuario(usuario.id))
            if token_anterior is not None:
                await unidad.sesiones.eliminar_por_hash(token_anterior.hash())
            token = self._generador.generar()
            sesion = Sesion.iniciar(usuario.id, token, ahora, self._politica, ip, user_agent)
            await unidad.usuarios.guardar(usuario)
            await unidad.sesiones.agregar(sesion)
            await unidad.confirmar()
        return InicioDeSesion(
            sesion=SesionDelPanel.de(usuario, membresia), token=token, expira_en=sesion.expira_en
        )
