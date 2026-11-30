import pytest

from minutas.api.esquemas_comunes import DiaHttp
from minutas.locales.dominio.dia_de_la_semana import DiaDeLaSemana


@pytest.mark.parametrize("dia", list(DiaDeLaSemana))
def test_dia_http_ida_y_vuelta_cubre_todos_los_dias(dia: DiaDeLaSemana) -> None:
    assert DiaHttp.desde_dominio(dia).a_dominio() == dia


def test_dia_http_usa_codigos_de_texto() -> None:
    assert [dia.value for dia in DiaHttp] == [
        "lunes",
        "martes",
        "miercoles",
        "jueves",
        "viernes",
        "sabado",
        "domingo",
    ]
