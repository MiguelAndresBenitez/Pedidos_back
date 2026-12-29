from datetime import UTC, datetime, timedelta

import pytest

from minutas.compartido.dominio.errores import NoEncontrado
from minutas.compartido.dominio.local_id import LocalId
from minutas.identidad.aplicacion.dar_de_alta_admin import DarDeAltaAdmin
from minutas.identidad.aplicacion.purgar_sesiones_vencidas import PurgarSesionesVencidas
from minutas.identidad.aplicacion.revocar_sesiones import RevocarSesiones, SesionesRevocadas
from minutas.identidad.dominio.email import Email
from minutas.identidad.dominio.errores import AdminYaInvitado, EmailRepetido, UsuarioNoEncontrado
from minutas.identidad.dominio.sesion import PoliticaDeSesiones, Sesion
from minutas.identidad.dominio.token import Token
from minutas.identidad.dominio.usuario import UsuarioSinVincular, UsuarioVinculado
from minutas.identidad.dominio.usuario_id import UsuarioId
from soporte.identidad_en_memoria import BaseDeIdentidadEnMemoria

AHORA = datetime(2026, 11, 13, 12, 0, tzinfo=UTC)
POLITICA = PoliticaDeSesiones(
    inactividad_maxima=timedelta(days=7), duracion_maxima=timedelta(days=30)
)
LOCAL = LocalId.generar()
ANA = Email("ana@ejemplo.com")


class LocalesFijos:
    async def obtener_local_id_por_slug(self, slug: str) -> LocalId:
        if slug != "la-esquina":
            raise NoEncontrado(f"No hay un local con el slug '{slug}'")
        return LOCAL


@pytest.fixture
def base() -> BaseDeIdentidadEnMemoria:
    return BaseDeIdentidadEnMemoria()


def alta(base: BaseDeIdentidadEnMemoria) -> DarDeAltaAdmin:
    return DarDeAltaAdmin(LocalesFijos(), base.crear_unidad_del_alta)


def vincular(base: BaseDeIdentidadEnMemoria, email: Email, sub: str) -> UsuarioId:
    usuario = UsuarioVinculado(id=UsuarioId.generar(), email=email, sub=sub)
    base.estado.usuarios[usuario.id] = usuario
    return usuario.id


def iniciar_sesion(base: BaseDeIdentidadEnMemoria, usuario_id: UsuarioId, cuando: datetime) -> None:
    sesion = Sesion.iniciar(usuario_id, Token(f"t-{cuando}"), cuando, POLITICA)
    base.estado.sesiones[sesion.id] = sesion


async def test_dar_de_alta_admin_crea_usuario_pendiente_y_membresia(
    base: BaseDeIdentidadEnMemoria,
) -> None:
    membresia = await alta(base).ejecutar("la-esquina", ANA)

    assert membresia.local_id == LOCAL
    [usuario] = base.estado.usuarios.values()
    assert usuario == UsuarioSinVincular(id=membresia.usuario_id, email=ANA)
    assert base.estado.membresias[usuario.id] == membresia


async def test_dar_de_alta_admin_con_una_invitacion_pendiente_falla(
    base: BaseDeIdentidadEnMemoria,
) -> None:
    await alta(base).ejecutar("la-esquina", ANA)

    with pytest.raises(AdminYaInvitado):
        await alta(base).ejecutar("la-esquina", ANA)
    assert len(base.estado.usuarios) == 1


async def test_dar_de_alta_admin_con_el_email_de_un_vinculado_invita_a_otro_usuario(
    base: BaseDeIdentidadEnMemoria,
) -> None:
    vincular(base, ANA, "sub-viejo")

    await alta(base).ejecutar("la-esquina", ANA)

    assert len(base.estado.usuarios) == 2


async def test_dar_de_alta_admin_de_un_local_inexistente_no_crea_nada(
    base: BaseDeIdentidadEnMemoria,
) -> None:
    with pytest.raises(NoEncontrado):
        await alta(base).ejecutar("otro", ANA)
    assert base.estado.usuarios == {}


async def test_revocar_sesiones_por_email_borra_todas_las_del_usuario(
    base: BaseDeIdentidadEnMemoria,
) -> None:
    ana = vincular(base, ANA, "sub-ana")
    iniciar_sesion(base, ana, AHORA)
    iniciar_sesion(base, ana, AHORA + timedelta(hours=1))

    revocadas = await RevocarSesiones(base.crear_unidad).ejecutar_por_email(ANA)
    assert revocadas == SesionesRevocadas(ana, 2)
    assert base.estado.sesiones == {}


async def test_revocar_sesiones_con_email_repetido_pide_el_id(
    base: BaseDeIdentidadEnMemoria,
) -> None:
    vincular(base, ANA, "sub-1")
    otra = vincular(base, ANA, "sub-2")
    iniciar_sesion(base, otra, AHORA)
    revocar = RevocarSesiones(base.crear_unidad)

    with pytest.raises(EmailRepetido):
        await revocar.ejecutar_por_email(ANA)
    assert (await revocar.ejecutar_por_id(otra)).cantidad == 1


async def test_revocar_sesiones_de_alguien_que_no_existe_falla(
    base: BaseDeIdentidadEnMemoria,
) -> None:
    revocar = RevocarSesiones(base.crear_unidad)

    with pytest.raises(UsuarioNoEncontrado):
        await revocar.ejecutar_por_email(ANA)
    with pytest.raises(UsuarioNoEncontrado):
        await revocar.ejecutar_por_id(UsuarioId.generar())


async def test_purgar_sesiones_vencidas_deja_las_vigentes(base: BaseDeIdentidadEnMemoria) -> None:
    ana = vincular(base, ANA, "sub-ana")
    iniciar_sesion(base, ana, AHORA - timedelta(days=8))
    iniciar_sesion(base, ana, AHORA - timedelta(days=1))

    assert await PurgarSesionesVencidas(base.crear_unidad, POLITICA).ejecutar(AHORA) == 1
    assert len(base.estado.sesiones) == 1
