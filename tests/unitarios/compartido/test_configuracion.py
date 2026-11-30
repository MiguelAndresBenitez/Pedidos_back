from datetime import timedelta
from pathlib import Path

import pytest
from pydantic import ValidationError

from minutas.compartido.infraestructura.configuracion import (
    Configuracion,
    ConfiguracionDeMigraciones,
)

URL_APP = "postgresql+asyncpg://minutas_app:clave@db:5432/minutas"
URL_OWNER = "postgresql+asyncpg://minutas_owner:clave@db:5432/minutas"
VARIABLES = (
    "URL_BASE_DE_DATOS",
    "URL_BASE_DE_DATOS_MIGRACIONES",
    "NIVEL_DE_REGISTRO",
    "ENTORNO",
    "DIRECTORIO_DE_IMAGENES",
    "URL_DE_IMAGENES",
    "GOOGLE_CLIENT_ID",
    "ORIGENES_PERMITIDOS",
    "SESION_INACTIVIDAD_MAXIMA",
    "SESION_DURACION_MAXIMA",
)


@pytest.fixture(autouse=True)
def entorno_vacio(monkeypatch: pytest.MonkeyPatch) -> None:
    for variable in VARIABLES:
        monkeypatch.delenv(f"MINUTAS_{variable}", raising=False)


@pytest.fixture
def entorno_minimo(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MINUTAS_URL_BASE_DE_DATOS", URL_APP)
    monkeypatch.setenv("MINUTAS_GOOGLE_CLIENT_ID", "minutas.apps.googleusercontent.com")
    monkeypatch.setenv("MINUTAS_ORIGENES_PERMITIDOS", "https://morfeed.app")


@pytest.mark.usefixtures("entorno_minimo")
def test_configuracion_lee_variables_con_prefijo_minutas() -> None:
    configuracion = Configuracion()

    assert configuracion.url_base_de_datos.get_secret_value() == URL_APP
    assert configuracion.nivel_de_registro == "INFO"
    assert configuracion.entorno == "desarrollo"
    assert configuracion.directorio_de_imagenes == Path("/var/lib/minutas/imagenes")
    assert configuracion.url_de_imagenes == "/api/v1/imagenes"
    assert configuracion.sesion_inactividad_maxima == timedelta(days=7)
    assert configuracion.sesion_duracion_maxima == timedelta(days=30)


@pytest.mark.usefixtures("entorno_minimo")
def test_configuracion_separa_los_origenes_permitidos(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MINUTAS_ORIGENES_PERMITIDOS", "https://morfeed.app, http://localhost:5173")

    assert Configuracion().origenes_permitidos == {"https://morfeed.app", "http://localhost:5173"}


@pytest.mark.usefixtures("entorno_minimo")
def test_configuracion_lee_la_duracion_de_la_sesion_en_iso_8601(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("MINUTAS_SESION_INACTIVIDAD_MAXIMA", "PT1H")

    assert Configuracion().sesion_inactividad_maxima == timedelta(hours=1)


@pytest.mark.usefixtures("entorno_minimo")
def test_configuracion_oculta_la_url_al_mostrarse() -> None:
    configuracion = Configuracion()

    assert "clave" not in repr(configuracion)
    assert "clave" not in str(configuracion.model_dump())


@pytest.mark.usefixtures("entorno_minimo")
def test_configuracion_ignora_la_url_del_owner(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MINUTAS_URL_BASE_DE_DATOS_MIGRACIONES", URL_OWNER)

    assert "url_base_de_datos_migraciones" not in Configuracion().model_dump()


@pytest.mark.usefixtures("entorno_minimo")
def test_configuracion_con_nivel_de_registro_desconocido_falla(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("MINUTAS_NIVEL_DE_REGISTRO", "CHARLATAN")

    with pytest.raises(ValidationError, match="nivel_de_registro"):
        Configuracion()


def test_configuracion_sin_url_de_base_de_datos_falla() -> None:
    with pytest.raises(ValidationError, match="url_base_de_datos"):
        Configuracion()


def test_configuracion_sin_client_id_ni_origenes_falla(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MINUTAS_URL_BASE_DE_DATOS", URL_APP)

    with pytest.raises(ValidationError, match=r"(?s)google_client_id.*origenes_permitidos"):
        Configuracion()


def test_configuracion_de_migraciones_lee_solo_la_url_del_owner(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("MINUTAS_URL_BASE_DE_DATOS_MIGRACIONES", URL_OWNER)

    configuracion = ConfiguracionDeMigraciones()

    assert list(configuracion.model_dump()) == ["url_base_de_datos_migraciones"]
    assert configuracion.url_base_de_datos_migraciones.get_secret_value() == URL_OWNER


@pytest.mark.usefixtures("entorno_minimo")
@pytest.mark.parametrize(
    "origenes",
    [
        "https://morfeed.app/",
        "https://Morfeed.app",
        "morfeed.app",
        "https://a.app/panel",
        ",",
        "https://morfeed.app:443",
        "http://morfeed.app:80",
    ],
)
def test_configuracion_con_un_origen_mal_escrito_falla(
    monkeypatch: pytest.MonkeyPatch, origenes: str
) -> None:
    monkeypatch.setenv("MINUTAS_ORIGENES_PERMITIDOS", origenes)

    with pytest.raises(ValidationError, match="orígenes inválidos"):
        Configuracion()


@pytest.mark.usefixtures("entorno_minimo")
def test_configuracion_con_inactividad_mayor_que_la_duracion_falla(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("MINUTAS_SESION_INACTIVIDAD_MAXIMA", "P31D")

    with pytest.raises(ValidationError, match="inactividad máxima"):
        Configuracion()


@pytest.mark.usefixtures("entorno_minimo")
def test_configuracion_de_produccion_exige_la_url_completa_de_las_imagenes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("MINUTAS_ENTORNO", "produccion")

    with pytest.raises(ValidationError, match="url_de_imagenes"):
        Configuracion()

    monkeypatch.setenv("MINUTAS_URL_DE_IMAGENES", "https://morfeed.app/api/v1/imagenes")
    assert Configuracion().url_de_imagenes == "https://morfeed.app/api/v1/imagenes"
