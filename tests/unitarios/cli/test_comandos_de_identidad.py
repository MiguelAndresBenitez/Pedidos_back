from datetime import timedelta

import pytest
from structlog.testing import capture_logs

from minutas.cli.__main__ import correr
from minutas.identidad.dominio.email import Email
from minutas.identidad.dominio.sesion import Sesion
from minutas.identidad.dominio.token import Token
from minutas.identidad.dominio.usuario import UsuarioVinculado
from minutas.identidad.dominio.usuario_id import UsuarioId
from soporte.servicios_en_memoria import POLITICA_DE_PRUEBA, ServiciosEnMemoria

ALTA_LOCAL = ["alta-local", "--slug", "la-esquina", "--nombre", "X", "--whatsapp", "5493515123456"]
ALTA_ADMIN = ["alta-admin", "--slug", "la-esquina", "--email", " Ana@Ejemplo.com "]
ANA = Email("ana@ejemplo.com")


def vincular(memoria: ServiciosEnMemoria, sub: str) -> UsuarioId:
    usuario = UsuarioVinculado(id=UsuarioId.generar(), email=ANA, sub=sub)
    memoria.identidad.estado.usuarios[usuario.id] = usuario
    sesion = Sesion.iniciar(usuario.id, Token(sub), memoria.reloj.ahora(), POLITICA_DE_PRUEBA)
    memoria.identidad.estado.sesiones[sesion.id] = sesion
    return usuario.id


async def test_alta_admin_invita_el_email_normalizado(
    memoria: ServiciosEnMemoria, capsys: pytest.CaptureFixture[str]
) -> None:
    await correr(ALTA_LOCAL, memoria.servicios)

    assert await correr(ALTA_ADMIN, memoria.servicios) == 0

    [usuario] = memoria.identidad.estado.usuarios.values()
    assert usuario.email == ANA
    assert "Admin invitado en 'la-esquina'" in capsys.readouterr().out


async def test_alta_admin_repetida_sale_con_1(
    memoria: ServiciosEnMemoria, capsys: pytest.CaptureFixture[str]
) -> None:
    await correr(ALTA_LOCAL, memoria.servicios)
    await correr(ALTA_ADMIN, memoria.servicios)

    assert await correr(ALTA_ADMIN, memoria.servicios) == 1
    assert "invitación pendiente" in capsys.readouterr().err


async def test_alta_admin_de_un_local_inexistente_sale_con_1(memoria: ServiciosEnMemoria) -> None:
    assert await correr(ALTA_ADMIN, memoria.servicios) == 1
    assert memoria.identidad.estado.usuarios == {}


async def test_revocar_sesiones_por_email_y_por_id(
    memoria: ServiciosEnMemoria, capsys: pytest.CaptureFixture[str]
) -> None:
    vincular(memoria, "sub-1")
    assert await correr(["revocar-sesiones", "--email", "ana@ejemplo.com"], memoria.servicios) == 0
    assert "Sesiones cerradas: 1" in capsys.readouterr().out

    otra = vincular(memoria, "sub-2")
    vincular(memoria, "sub-3")
    assert await correr(["revocar-sesiones", "--email", "ana@ejemplo.com"], memoria.servicios) == 1
    assert "indicá el id" in capsys.readouterr().err
    argv = ["revocar-sesiones", "--usuario-id", str(otra)]
    assert await correr(argv, memoria.servicios) == 0


async def test_revocar_sesiones_sin_email_ni_id_es_un_error_de_uso(
    memoria: ServiciosEnMemoria,
) -> None:
    with pytest.raises(SystemExit) as salida:
        await correr(["revocar-sesiones"], memoria.servicios)

    assert salida.value.code == 2


async def test_purgar_sesiones_borra_las_vencidas(
    memoria: ServiciosEnMemoria, capsys: pytest.CaptureFixture[str]
) -> None:
    vincular(memoria, "sub-1")
    memoria.reloj.avanzar(timedelta(days=8))

    assert await correr(["purgar-sesiones"], memoria.servicios) == 0
    assert "Sesiones vencidas borradas: 1" in capsys.readouterr().out


async def test_el_email_no_llega_al_log_de_la_consola(memoria: ServiciosEnMemoria) -> None:
    await correr(ALTA_LOCAL, memoria.servicios)
    with capture_logs() as eventos:
        await correr(ALTA_ADMIN, memoria.servicios)
        await correr(["revocar-sesiones", "--email", "nadie@ejemplo.com"], memoria.servicios)

    assert eventos
    assert "ejemplo.com" not in str(eventos).lower()


async def test_la_consola_registra_el_id_del_usuario_y_cuantas_sesiones_cerro(
    memoria: ServiciosEnMemoria,
) -> None:
    usuario_id = vincular(memoria, "sub-1")
    with capture_logs() as eventos:
        await correr(["revocar-sesiones", "--email", "ana@ejemplo.com"], memoria.servicios)

    [revocadas] = [e for e in eventos if e["event"] == "sesiones_revocadas"]
    assert revocadas["usuario_id"] == str(usuario_id)
    assert revocadas["cantidad"] == 1
