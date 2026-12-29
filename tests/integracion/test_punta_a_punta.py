import io
from collections.abc import AsyncIterator
from dataclasses import replace
from datetime import UTC, datetime, time
from pathlib import Path

import httpx
import pytest
from PIL import Image
from pydantic import SecretStr

from minutas.api.app import crear_app
from minutas.cli.__main__ import correr
from minutas.compartido.infraestructura.configuracion import Configuracion
from minutas.composicion import Servicios, crear_casos_de_uso, crear_servicios
from minutas.locales.aplicacion.version_del_local import VersionDelLocal
from minutas.locales.aplicacion.vista_del_panel import PanelDisponible
from minutas.locales.dominio.dia_de_la_semana import DiaDeLaSemana
from minutas.locales.dominio.franja_horaria import FranjaHoraria
from minutas.locales.dominio.horario import Horario
from minutas.locales.dominio.imagen import TipoDeImagen
from minutas.locales.dominio.slug import Slug
from soporte.base_de_prueba import BaseDePrueba
from soporte.identidad_en_memoria import VerificadorFalso
from soporte.reloj_fijo import RelojFijo

pytestmark = pytest.mark.integracion

ORIGEN = "https://morfeed.app"


def horario_de_todo_el_dia() -> Horario:
    """Abierto toda la semana: cada franja va de un corte (06:00) hasta un minuto antes del otro."""
    return Horario(tuple(FranjaHoraria(dia, time(6), time(5, 59)) for dia in DiaDeLaSemana))


async def leer_foto() -> bytes:
    return foto()


def foto() -> bytes:
    salida = io.BytesIO()
    Image.new("RGB", (1024, 1024), "blue").save(salida, format="PNG")
    return salida.getvalue()


@pytest.fixture
def configuracion(base_migrada: BaseDePrueba, tmp_path: Path) -> Configuracion:
    return Configuracion(
        url_base_de_datos=SecretStr(base_migrada.url_app()),
        directorio_de_imagenes=tmp_path / "imagenes",
        google_client_id="minutas.apps.googleusercontent.com",
        origenes_permitidos=frozenset({ORIGEN}),
    )


@pytest.fixture
def verificador() -> VerificadorFalso:
    """Google es lo único falso: base, repositorios, imágenes y API son los reales."""
    verificador = VerificadorFalso()
    verificador.registrar("credencial-de-ana", "sub-de-ana", "ana@ejemplo.com")
    verificador.registrar("credencial-de-beto", "sub-de-beto", "beto@ejemplo.com")
    return verificador


@pytest.fixture
async def servicios(
    configuracion: Configuracion, verificador: VerificadorFalso
) -> AsyncIterator[Servicios]:
    # Reloj fijo con el local abierto: el horario lo deja cerrado un minuto por día.
    reloj = RelojFijo(datetime(2026, 11, 7, 15, 0, tzinfo=UTC))
    servicios = replace(
        crear_servicios(configuracion), reloj=reloj, verificador_de_identidad=verificador
    )
    yield servicios
    await servicios.cerrar()


@pytest.fixture
async def cliente(
    configuracion: Configuracion, servicios: Servicios
) -> AsyncIterator[httpx.AsyncClient]:
    transporte = httpx.ASGITransport(app=crear_app(configuracion, servicios))
    async with httpx.AsyncClient(
        transport=transporte, base_url="https://testserver", headers={"Origin": ORIGEN}
    ) as cliente:
        yield cliente


async def test_local_dado_de_alta_por_consola_abre_su_tienda_y_se_suspende(
    servicios: Servicios, cliente: httpx.AsyncClient
) -> None:
    alta = ["alta-local", "--slug", "la-esquina", "--nombre", "La Esquina"]
    assert await correr([*alta, "--whatsapp", "0351 15 512-3456"], servicios) == 0

    # Sin panel hasta la 1b: los horarios y el logo se cargan con los casos de uso.
    casos = crear_casos_de_uso(servicios)
    async with servicios.crear_unidad_del_directorio() as directorio:
        local_id = await directorio.directorio.obtener_local_id_por_slug(Slug("la-esquina"))
    ahora = servicios.reloj.ahora()
    horario = await casos.reemplazar_horario.ejecutar(
        local_id, VersionDelLocal(0), horario_de_todo_el_dia(), ahora
    )
    panel = await casos.subir_imagen_del_local.ejecutar(
        local_id, horario.version, TipoDeImagen.LOGO, leer_foto, ahora
    )
    assert isinstance(panel, PanelDisponible)

    tienda = (await cliente.get("/api/v1/tiendas/la-esquina")).json()
    assert tienda["abierto_ahora"] is True
    assert tienda["whatsapp"] == "5493515123456"
    assert tienda["logo_url"] == panel.logo_url
    logo = await cliente.get(tienda["logo_url"])
    assert logo.status_code == 200
    assert Image.open(io.BytesIO(logo.content)).size == (512, 512)

    assert await correr(["suspender-local", "--slug", "la-esquina"], servicios) == 0
    suspendida = await cliente.get("/api/v1/tiendas/la-esquina")
    assert suspendida.json() == {"disponible": False, "slug": "la-esquina"}


async def test_admin_invitado_por_consola_configura_su_tienda_desde_el_panel(
    servicios: Servicios, cliente: httpx.AsyncClient
) -> None:
    alta = ["alta-local", "--slug", "la-esquina", "--nombre", "La Esquina"]
    assert await correr([*alta, "--whatsapp", "0351 15 512-3456"], servicios) == 0
    admin = ["alta-admin", "--slug", "la-esquina", "--email", "ana@ejemplo.com"]
    assert await correr(admin, servicios) == 0

    await cliente.post("/api/v1/auth/nonce")
    sesion = await cliente.post("/api/v1/auth/google", json={"credencial": "credencial-de-ana"})
    assert sesion.json()["rol"] == "admin"

    etag = (await cliente.get("/api/v1/panel/local")).headers["etag"]
    franjas = [
        {"dia": dia.name.lower(), "apertura": "06:00", "cierre": "05:59"} for dia in DiaDeLaSemana
    ]
    horarios = await cliente.put(
        "/api/v1/panel/local/horarios", json={"franjas": franjas}, headers={"If-Match": etag}
    )
    assert horarios.json()["abierto_ahora"] is True
    logo = await cliente.post(
        "/api/v1/panel/local/logo",
        files={"archivo": ("logo.png", foto(), "image/png")},
        headers={"If-Match": horarios.headers["etag"]},
    )
    assert logo.status_code == 200

    tienda = (await cliente.get("/api/v1/tiendas/la-esquina")).json()
    assert tienda["abierto_ahora"] is True
    assert tienda["logo_url"] == logo.json()["logo_url"]

    assert await correr(["revocar-sesiones", "--email", "ana@ejemplo.com"], servicios) == 0
    assert (await cliente.get("/api/v1/panel/local")).status_code == 401


async def test_un_admin_no_ve_ni_modifica_otro_local(
    servicios: Servicios, cliente: httpx.AsyncClient
) -> None:
    for slug, email in (("local-a", "ana@ejemplo.com"), ("local-b", "beto@ejemplo.com")):
        alta = ["alta-local", "--slug", slug, "--nombre", slug, "--whatsapp", "5493515123456"]
        assert await correr(alta, servicios) == 0
        assert await correr(["alta-admin", "--slug", slug, "--email", email], servicios) == 0
    await cliente.post("/api/v1/auth/nonce")
    await cliente.post("/api/v1/auth/google", json={"credencial": "credencial-de-ana"})

    panel = await cliente.get("/api/v1/panel/local", params={"slug": "local-b"})
    assert panel.json()["slug"] == "local-a"
    cuerpo = {
        "nombre": "Cambiado por Ana",
        "descripcion": None,
        "direccion": None,
        "whatsapp": "5493515123456",
        "color": "#000000",
        "modalidades": ["delivery"],
    }
    escrito = await cliente.put(
        "/api/v1/panel/local/datos",
        json=cuerpo,
        headers={"If-Match": panel.headers["etag"]},
        params={"local_id": "local-b"},
    )
    assert escrito.status_code == 200

    otro = (await cliente.get("/api/v1/tiendas/local-b")).json()
    propio = (await cliente.get("/api/v1/tiendas/local-a")).json()
    assert otro["nombre"] == "local-b"
    assert propio["nombre"] == "Cambiado por Ana"
