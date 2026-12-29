import ast
from pathlib import Path

import pytest

import minutas.composicion
import minutas.identidad
from minutas.composicion import crear_casos_de_uso
from minutas.identidad.dominio.email import Email
from minutas.locales.dominio.errores import LocalNoEncontrado
from minutas.locales.dominio.modalidad import Modalidad
from minutas.locales.dominio.slug import Slug
from minutas.locales.dominio.whatsapp import Whatsapp
from soporte.servicios_en_memoria import ServiciosEnMemoria


async def test_dar_de_alta_admin_resuelve_el_slug_con_el_directorio_de_locales(
    memoria: ServiciosEnMemoria,
) -> None:
    casos = crear_casos_de_uso(memoria.servicios)
    local = await casos.dar_de_alta_local.ejecutar(
        Slug("la-esquina"), "La Esquina", Whatsapp("5493515123456"), frozenset(Modalidad)
    )

    membresia = await casos.dar_de_alta_admin.ejecutar("la-esquina", Email("ana@ejemplo.com"))

    assert membresia.local_id == local.id


async def test_dar_de_alta_admin_de_un_slug_inexistente_falla_como_en_locales(
    memoria: ServiciosEnMemoria,
) -> None:
    casos = crear_casos_de_uso(memoria.servicios)

    with pytest.raises(LocalNoEncontrado):
        await casos.dar_de_alta_admin.ejecutar("no-existe", Email("ana@ejemplo.com"))


def modulos_importados(ruta: Path) -> set[str]:
    """Los módulos que importa un archivo, o cualquier archivo de un paquete."""
    archivos = [ruta] if ruta.is_file() else sorted(ruta.rglob("*.py"))
    importados: set[str] = set()
    for archivo in archivos:
        for nodo in ast.walk(ast.parse(archivo.read_text())):
            if isinstance(nodo, ast.ImportFrom) and nodo.module:
                importados.add(nodo.module)
            if isinstance(nodo, ast.Import):
                importados.update(alias.name for alias in nodo.names)
    return importados


def test_la_composicion_no_importa_la_capa_http() -> None:
    importados = modulos_importados(Path(minutas.composicion.__file__))
    assert "minutas.locales.aplicacion.panel_del_local" in importados
    assert not [modulo for modulo in importados if modulo.startswith("minutas.api")]


def test_identidad_no_importa_locales() -> None:
    """Se comunican por puertos que define Identidad; el puente vive en la composición."""
    importados = modulos_importados(Path(minutas.identidad.__file__).parent)
    assert importados
    assert not [modulo for modulo in importados if modulo.startswith("minutas.locales")]


async def test_dar_de_alta_admin_con_un_slug_mal_formado_es_local_no_encontrado(
    memoria: ServiciosEnMemoria,
) -> None:
    with pytest.raises(LocalNoEncontrado):
        await crear_casos_de_uso(memoria.servicios).dar_de_alta_admin.ejecutar(
            "API", Email("ana@ejemplo.com")
        )
