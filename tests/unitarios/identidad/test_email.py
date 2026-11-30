import pytest

from minutas.identidad.dominio.email import Email
from minutas.identidad.dominio.errores import EmailInvalido


def test_desde_texto_normaliza_mayusculas_y_espacios() -> None:
    assert Email.desde_texto("  Ana@Ejemplo.COM ") == Email("ana@ejemplo.com")


@pytest.mark.parametrize("texto", ["", "ana", "ana@", "ana@ejemplo", "a b@ejemplo.com"])
def test_desde_texto_rechaza_lo_que_no_es_un_email(texto: str) -> None:
    with pytest.raises(EmailInvalido):
        Email.desde_texto(texto)


def test_crear_con_mayusculas_falla() -> None:
    with pytest.raises(EmailInvalido):
        Email("Ana@ejemplo.com")
