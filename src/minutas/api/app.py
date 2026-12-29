"""Fábrica de la aplicación FastAPI: raíz de composición HTTP."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from minutas import __version__
from minutas.api.cookies import manejar_sesion_requerida
from minutas.api.errores_http import registrar_manejadores_de_errores
from minutas.api.middleware_de_origen import MiddlewareDeOrigen
from minutas.api.middleware_de_solicitud import MiddlewareDeSolicitud
from minutas.api.rutas_de_auth import router_de_auth
from minutas.api.rutas_de_imagenes import router_de_imagenes
from minutas.api.rutas_de_tiendas import router_de_tiendas
from minutas.api.rutas_del_panel import router_del_panel
from minutas.api.salud import router_de_salud
from minutas.compartido.infraestructura.configuracion import Configuracion
from minutas.compartido.infraestructura.registro import configurar_registro
from minutas.composicion import Servicios, crear_casos_de_uso, crear_servicios
from minutas.identidad.dominio.errores import SesionRequerida


def crear_app(configuracion: Configuracion, servicios: Servicios) -> FastAPI:
    configurar_registro(configuracion.nivel_de_registro)

    @asynccontextmanager
    async def ciclo_de_vida(_: FastAPI) -> AsyncIterator[None]:
        yield
        await servicios.cerrar()

    app = FastAPI(title="Minutas", version=__version__, lifespan=ciclo_de_vida)
    app.state.configuracion = configuracion
    app.state.servicios = servicios
    app.state.casos_de_uso = crear_casos_de_uso(servicios)
    # El último agregado es el más externo: el 403 de origen sale con su `request_id`.
    app.add_middleware(MiddlewareDeOrigen, origenes_permitidos=configuracion.origenes_permitidos)
    app.add_middleware(MiddlewareDeSolicitud)
    app.include_router(router_de_salud)
    app.include_router(router_de_tiendas)
    app.include_router(router_de_imagenes)
    app.include_router(router_de_auth)
    app.include_router(router_del_panel)
    registrar_manejadores_de_errores(app)
    app.add_exception_handler(SesionRequerida, manejar_sesion_requerida)
    return app


def crear_app_desde_entorno() -> FastAPI:
    """Entrada para uvicorn: `uvicorn --factory minutas.api.app:crear_app_desde_entorno`."""
    configuracion = Configuracion()
    return crear_app(configuracion, crear_servicios(configuracion))
