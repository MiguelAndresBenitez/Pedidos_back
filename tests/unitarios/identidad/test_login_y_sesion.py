from datetime import UTC, datetime, timedelta

import pytest

from minutas.compartido.dominio.local_id import LocalId
from minutas.identidad.aplicacion.cerrar_sesion import CerrarSesion
from minutas.identidad.aplicacion.crear_nonce_de_login import CrearNonceDeLogin
from minutas.identidad.aplicacion.iniciar_sesion_con_google import IniciarSesionConGoogle
from minutas.identidad.aplicacion.obtener_sesion_vigente import ObtenerSesionVigente
from minutas.identidad.dominio.email import Email
from minutas.identidad.dominio.errores import (
    SesionRequerida,
    TokenInvalido,
    UsuarioNoHabilitado,
)
from minutas.identidad.dominio.membresia import Membresia, Rol
from minutas.identidad.dominio.sesion import PoliticaDeSesiones
from minutas.identidad.dominio.token import Token
from minutas.identidad.dominio.usuario import UsuarioVinculado, invitar_usuario
from soporte.identidad_en_memoria import (
    BaseDeIdentidadEnMemoria,
    GeneradorDeTokensFijo,
    VerificadorFalso,
)

AHORA = datetime(2026, 11, 13, 12, 0, tzinfo=UTC)
POLITICA = PoliticaDeSesiones(
    inactividad_maxima=timedelta(days=7), duracion_maxima=timedelta(days=30)
)
LOCAL = LocalId.generar()
ANA = Email("ana@ejemplo.com")
SECRETO = Token("secreto-del-nonce")


@pytest.fixture
def base() -> BaseDeIdentidadEnMemoria:
    """Ana invitada como admin de un local, todavía sin entrar."""
    base = BaseDeIdentidadEnMemoria()
    ana = invitar_usuario(ANA)
    base.estado.usuarios[ana.id] = ana
    base.estado.membresias[ana.id] = Membresia(ana.id, LOCAL)
    return base


@pytest.fixture
def verificador() -> VerificadorFalso:
    verificador = VerificadorFalso()
    verificador.registrar("credencial-de-ana", "sub-ana", "ana@ejemplo.com")
    return verificador


def login(base: BaseDeIdentidadEnMemoria, verificador: VerificadorFalso) -> IniciarSesionConGoogle:
    return IniciarSesionConGoogle(verificador, GeneradorDeTokensFijo(), base.crear_unidad, POLITICA)


def test_crear_nonce_de_login_da_el_hash_del_secreto() -> None:
    nonce = CrearNonceDeLogin(GeneradorDeTokensFijo()).ejecutar()

    assert nonce.secreto == Token("token-1")
    assert nonce.nonce == Token("token-1").hash()


async def test_iniciar_sesion_vincula_y_crea_la_sesion(
    base: BaseDeIdentidadEnMemoria, verificador: VerificadorFalso
) -> None:
    inicio = await login(base, verificador).ejecutar("credencial-de-ana", SECRETO, AHORA)

    assert inicio.sesion.local_id == LOCAL
    assert inicio.sesion.rol == Rol.ADMIN
    assert inicio.token == Token("token-1")
    assert verificador.ultimo_nonce == SECRETO.hash()
    [usuario] = base.estado.usuarios.values()
    assert isinstance(usuario, UsuarioVinculado)
    assert usuario.sub == "sub-ana"
    [sesion] = base.estado.sesiones.values()
    assert sesion.hash_del_token == Token("token-1").hash()


async def test_iniciar_sesion_sin_el_secreto_del_nonce_es_token_invalido(
    base: BaseDeIdentidadEnMemoria, verificador: VerificadorFalso
) -> None:
    with pytest.raises(TokenInvalido):
        await login(base, verificador).ejecutar("credencial-de-ana", None, AHORA)
    assert verificador.ultimo_nonce is None


async def test_iniciar_sesion_sin_invitacion_no_esta_habilitado(
    base: BaseDeIdentidadEnMemoria, verificador: VerificadorFalso
) -> None:
    verificador.registrar("credencial-de-beto", "sub-beto", "beto@ejemplo.com")

    with pytest.raises(UsuarioNoHabilitado):
        await login(base, verificador).ejecutar("credencial-de-beto", SECRETO, AHORA)
    assert base.estado.sesiones == {}


async def test_iniciar_sesion_con_el_email_de_un_vinculado_ajeno_no_esta_habilitado(
    base: BaseDeIdentidadEnMemoria, verificador: VerificadorFalso
) -> None:
    await login(base, verificador).ejecutar("credencial-de-ana", SECRETO, AHORA)
    verificador.registrar("otra-cuenta", "sub-otro", "ana@ejemplo.com")

    with pytest.raises(UsuarioNoHabilitado):
        await login(base, verificador).ejecutar("otra-cuenta", SECRETO, AHORA)


async def test_obtener_sesion_vigente_devuelve_usuario_local_y_rol(
    base: BaseDeIdentidadEnMemoria, verificador: VerificadorFalso
) -> None:
    inicio = await login(base, verificador).ejecutar("credencial-de-ana", SECRETO, AHORA)
    luego = AHORA + timedelta(hours=2)

    sesion = await ObtenerSesionVigente(base.crear_unidad, POLITICA).ejecutar(inicio.token, luego)

    assert sesion == inicio.sesion
    [guardada] = base.estado.sesiones.values()
    assert guardada.ultimo_uso_en == luego


async def test_obtener_sesion_vigente_vencida_o_desconocida_falla(
    base: BaseDeIdentidadEnMemoria, verificador: VerificadorFalso
) -> None:
    inicio = await login(base, verificador).ejecutar("credencial-de-ana", SECRETO, AHORA)
    obtener = ObtenerSesionVigente(base.crear_unidad, POLITICA)

    with pytest.raises(SesionRequerida):
        await obtener.ejecutar(inicio.token, AHORA + timedelta(days=8))
    with pytest.raises(SesionRequerida):
        await obtener.ejecutar(Token("otro"), AHORA)


async def test_obtener_sesion_vigente_sin_membresia_no_esta_habilitado(
    base: BaseDeIdentidadEnMemoria, verificador: VerificadorFalso
) -> None:
    inicio = await login(base, verificador).ejecutar("credencial-de-ana", SECRETO, AHORA)
    base.estado.membresias.clear()

    with pytest.raises(UsuarioNoHabilitado):
        await ObtenerSesionVigente(base.crear_unidad, POLITICA).ejecutar(inicio.token, AHORA)


async def test_cerrar_sesion_borra_la_sesion_y_es_idempotente(
    base: BaseDeIdentidadEnMemoria, verificador: VerificadorFalso
) -> None:
    inicio = await login(base, verificador).ejecutar("credencial-de-ana", SECRETO, AHORA)

    await CerrarSesion(base.crear_unidad).ejecutar(inicio.token)
    await CerrarSesion(base.crear_unidad).ejecutar(inicio.token)

    assert base.estado.sesiones == {}


async def test_iniciar_sesion_cierra_la_sesion_anterior_del_navegador(
    base: BaseDeIdentidadEnMemoria, verificador: VerificadorFalso
) -> None:
    primera = await login(base, verificador).ejecutar("credencial-de-ana", SECRETO, AHORA)

    await login(base, verificador).ejecutar(
        "credencial-de-ana", SECRETO, AHORA, token_anterior=primera.token
    )

    assert len(base.estado.sesiones) == 1


async def test_obtener_sesion_vigente_antes_de_una_hora_no_escribe(
    base: BaseDeIdentidadEnMemoria, verificador: VerificadorFalso
) -> None:
    inicio = await login(base, verificador).ejecutar("credencial-de-ana", SECRETO, AHORA)
    antes = base.estado

    await ObtenerSesionVigente(base.crear_unidad, POLITICA).ejecutar(
        inicio.token, AHORA + timedelta(minutes=30)
    )

    assert base.estado is antes
