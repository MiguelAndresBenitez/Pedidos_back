from datetime import UTC, datetime, timedelta

import pytest

from minutas.identidad.dominio.errores import SesionRequerida
from minutas.identidad.dominio.sesion import PoliticaDeSesiones, Sesion
from minutas.identidad.dominio.token import Token
from minutas.identidad.dominio.usuario_id import UsuarioId

INICIO = datetime(2026, 11, 13, 12, 0, tzinfo=UTC)
POLITICA = PoliticaDeSesiones(
    inactividad_maxima=timedelta(days=7), duracion_maxima=timedelta(days=30)
)
TOKEN = Token("token-fijo")


def iniciar(user_agent: str | None = None) -> Sesion:
    return Sesion.iniciar(UsuarioId.generar(), TOKEN, INICIO, POLITICA, "1.2.3.4", user_agent)


def test_iniciar_guarda_solo_el_hash_y_vence_a_los_30_dias() -> None:
    sesion = iniciar()

    assert sesion.hash_del_token == TOKEN.hash()
    assert "token-fijo" not in repr(sesion)
    assert TOKEN.hash() not in repr(sesion)
    assert sesion.expira_en == INICIO + timedelta(days=30)
    assert sesion.ultimo_uso_en == INICIO


def test_iniciar_recorta_el_user_agent_y_guarda_vacio_como_nulo() -> None:
    assert iniciar("x" * 1000).user_agent == "x" * 512
    assert iniciar("").user_agent is None


ANTES_DE_LA_INACTIVIDAD = (INICIO, INICIO + timedelta(days=7) - timedelta(seconds=1))
EN_LA_INACTIVIDAD = (INICIO, INICIO + timedelta(days=7))
ANTES_DEL_TOPE = (INICIO + timedelta(days=29), INICIO + timedelta(days=30) - timedelta(seconds=1))
EN_EL_TOPE = (INICIO + timedelta(days=29), INICIO + timedelta(days=30))


@pytest.mark.parametrize(("ultimo_uso", "ahora"), [ANTES_DE_LA_INACTIVIDAD, ANTES_DEL_TOPE])
def test_asegurar_vigente_antes_de_los_topes_no_falla(
    ultimo_uso: datetime, ahora: datetime
) -> None:
    iniciar().registrar_uso(ultimo_uso).asegurar_vigente(ahora, POLITICA)


@pytest.mark.parametrize(("ultimo_uso", "ahora"), [EN_LA_INACTIVIDAD, EN_EL_TOPE])
def test_asegurar_vigente_en_un_tope_falla(ultimo_uso: datetime, ahora: datetime) -> None:
    usada = iniciar().registrar_uso(ultimo_uso)

    assert not usada.esta_vigente(ahora, POLITICA)
    with pytest.raises(SesionRequerida):
        usada.asegurar_vigente(ahora, POLITICA)


def test_registrar_uso_mueve_el_ultimo_uso_solo_cada_una_hora() -> None:
    sesion = iniciar()

    assert sesion.registrar_uso(INICIO + timedelta(minutes=59)).ultimo_uso_en == INICIO
    hora = INICIO + timedelta(hours=1)
    assert sesion.registrar_uso(hora).ultimo_uso_en == hora


def test_hash_del_token_es_sha256_en_hexadecimal() -> None:
    esperado = "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
    assert Token("abc").hash() == esperado


def test_repr_del_token_no_muestra_el_valor() -> None:
    assert "secreto" not in repr(Token("secreto"))


def test_politica_con_la_inactividad_mayor_que_la_duracion_falla() -> None:
    with pytest.raises(ValueError, match="inactividad"):
        PoliticaDeSesiones(
            inactividad_maxima=timedelta(days=31), duracion_maxima=timedelta(days=30)
        )
