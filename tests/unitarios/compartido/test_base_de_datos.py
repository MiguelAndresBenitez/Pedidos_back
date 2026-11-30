from minutas.compartido.infraestructura.base_de_datos import crear_motor

URL = "postgresql+asyncpg://minutas_app:clave@localhost:5432/minutas"


def test_crear_motor_oculta_los_parametros_en_los_errores() -> None:
    assert crear_motor(URL).sync_engine.hide_parameters is True
