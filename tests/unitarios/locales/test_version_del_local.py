import pytest

from minutas.locales.aplicacion.version_del_local import VersionDelLocal


def test_version_del_local_se_muestra_como_su_numero() -> None:
    assert str(VersionDelLocal(3)) == "3"


def test_version_del_local_negativa_falla() -> None:
    with pytest.raises(ValueError, match="negativa"):
        VersionDelLocal(-1)
