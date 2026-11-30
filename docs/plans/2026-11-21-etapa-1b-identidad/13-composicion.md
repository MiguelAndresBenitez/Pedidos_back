# Tarea 13: Identidad en la raíz de composición

**Archivos:**
- Modificar: `src/minutas/composicion.py`
- Modificar: `tests/soporte/servicios_en_memoria.py`
- Test: `tests/unitarios/test_arquitectura.py`

---

## Decisiones de diseño

**`Servicios` suma:** las fábricas de las dos unidades de Identidad, el verificador de Google (con un cliente HTTP que `cerrar` también cierra), el generador de tokens y la `PoliticaDeSesiones` armada desde la configuración: el dominio no lee variables de entorno.

**`CasosDeUso` suma** los siete casos de uso de Identidad; los del panel se arman sobre un `PanelDelLocal` compartido.

**El puente entre contextos:** `LocalesDeLaPlataformaDesdeLocales` implementa el puerto de Identidad con el directorio de Locales. Está en `composicion.py` porque es el único lugar que importa los dos contextos. Un slug mal formado no es de ningún local: `LocalNoEncontrado`, como promete el puerto.

**Tests de arquitectura:** fijan que `composicion.py` no importa la capa HTTP y que ningún módulo de `minutas.identidad` importa `minutas.locales`.

---

## Paso 1: Escribir el test que falla

`tests/soporte/servicios_en_memoria.py` (cambios):

```diff
@@ -1,9 +1,15 @@
 """Servicios de la app armados con dobles en memoria, para la API y la consola sin base."""
 
 from dataclasses import dataclass
-from datetime import UTC, datetime
+from datetime import UTC, datetime, timedelta
 
 from minutas.composicion import Servicios
+from minutas.identidad.dominio.sesion import PoliticaDeSesiones
+from soporte.identidad_en_memoria import (
+    BaseDeIdentidadEnMemoria,
+    GeneradorDeTokensFijo,
+    VerificadorFalso,
+)
 from soporte.imagenes_en_memoria import (
     AlmacenDeImagenesEnMemoria,
     LectorSinImagenes,
@@ -14,6 +20,9 @@ from soporte.reloj_fijo import RelojFijo
 
 # Viernes 6/11/2026 a las 21:00 en Buenos Aires.
 INSTANTE_DE_PRUEBA = datetime(2026, 11, 7, 0, 0, tzinfo=UTC)
+POLITICA_DE_PRUEBA = PoliticaDeSesiones(
+    inactividad_maxima=timedelta(days=7), duracion_maxima=timedelta(days=30)
+)
 
 
 @dataclass
@@ -21,6 +30,8 @@ class ServiciosEnMemoria:
     locales: BaseDeLocalesEnMemoria
     reloj: RelojFijo
     almacen: AlmacenDeImagenesEnMemoria
+    identidad: BaseDeIdentidadEnMemoria
+    verificador: VerificadorFalso
     servicios: Servicios
 
 
@@ -32,6 +43,8 @@ def crear_servicios_en_memoria() -> ServiciosEnMemoria:
     locales = BaseDeLocalesEnMemoria()
     reloj = RelojFijo(INSTANTE_DE_PRUEBA)
     almacen = AlmacenDeImagenesEnMemoria()
+    identidad = BaseDeIdentidadEnMemoria()
+    verificador = VerificadorFalso()
     servicios = Servicios(
         crear_unidad_del_local=locales.crear_unidad_del_local,
         crear_unidad_del_directorio=locales.crear_unidad_del_directorio,
@@ -39,6 +52,11 @@ def crear_servicios_en_memoria() -> ServiciosEnMemoria:
         procesador_de_imagenes=ProcesadorDeImagenesFalso(),
         almacen_de_imagenes=almacen,
         lector_de_imagenes=LectorSinImagenes(),
+        crear_unidad_de_identidad=identidad.crear_unidad,
+        crear_unidad_del_alta_de_admin=identidad.crear_unidad_del_alta,
+        verificador_de_identidad=verificador,
+        generador_de_tokens=GeneradorDeTokensFijo(),
+        politica_de_sesiones=POLITICA_DE_PRUEBA,
         cerrar=no_cerrar_nada,
     )
-    return ServiciosEnMemoria(locales, reloj, almacen, servicios)
+    return ServiciosEnMemoria(locales, reloj, almacen, identidad, verificador, servicios)
```

`tests/unitarios/test_arquitectura.py`:

```python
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


def modulos_importados(paquete: Path) -> set[str]:
    """Los módulos que importa cualquier archivo del paquete."""
    importados: set[str] = set()
    for archivo in paquete.rglob("*.py"):
        for nodo in ast.walk(ast.parse(archivo.read_text())):
            if isinstance(nodo, ast.ImportFrom) and nodo.module:
                importados.add(nodo.module)
            if isinstance(nodo, ast.Import):
                importados.update(alias.name for alias in nodo.names)
    return importados


def test_la_composicion_no_importa_la_capa_http() -> None:
    importados = modulos_importados(Path(minutas.composicion.__file__))
    assert not [modulo for modulo in importados if modulo.startswith("minutas.api")]


def test_identidad_no_importa_locales() -> None:
    """Se comunican por puertos que define Identidad; el puente vive en la composición."""
    importados = modulos_importados(Path(minutas.identidad.__file__).parent)
    assert not [modulo for modulo in importados if modulo.startswith("minutas.locales")]


async def test_dar_de_alta_admin_con_un_slug_mal_formado_es_local_no_encontrado(
    memoria: ServiciosEnMemoria,
) -> None:
    with pytest.raises(LocalNoEncontrado):
        await crear_casos_de_uso(memoria.servicios).dar_de_alta_admin.ejecutar(
            "API", Email("ana@ejemplo.com")
        )
```

## Paso 2: Correr el test y ver que falla

Run: `uv run pytest tests/unitarios/test_arquitectura.py -v`
Expected: FAIL con `AttributeError: 'CasosDeUso' object has no attribute 'dar_de_alta_admin'`

## Paso 3: Implementación

`src/minutas/composicion.py` (cambios):

```diff
@@ -3,6 +3,8 @@
 from collections.abc import Awaitable, Callable
 from dataclasses import dataclass
 
+import httpx
+
 from minutas.compartido.aplicacion.reloj import Reloj
 from minutas.compartido.dominio.local_id import LocalId
 from minutas.compartido.infraestructura.base_de_datos import (
@@ -11,6 +13,31 @@ from minutas.compartido.infraestructura.base_de_datos import (
 )
 from minutas.compartido.infraestructura.configuracion import Configuracion
 from minutas.compartido.infraestructura.reloj_del_sistema import RelojDelSistema
+from minutas.identidad.aplicacion.cerrar_sesion import CerrarSesion
+from minutas.identidad.aplicacion.crear_nonce_de_login import CrearNonceDeLogin
+from minutas.identidad.aplicacion.dar_de_alta_admin import DarDeAltaAdmin
+from minutas.identidad.aplicacion.generador_de_tokens import GeneradorDeTokens
+from minutas.identidad.aplicacion.iniciar_sesion_con_google import IniciarSesionConGoogle
+from minutas.identidad.aplicacion.obtener_sesion_vigente import ObtenerSesionVigente
+from minutas.identidad.aplicacion.purgar_sesiones_vencidas import PurgarSesionesVencidas
+from minutas.identidad.aplicacion.revocar_sesiones import RevocarSesiones
+from minutas.identidad.aplicacion.unidades_de_trabajo import (
+    FabricaDeUnidadesDeIdentidad,
+    FabricaDeUnidadesDelAltaDeAdmin,
+    UnidadDeIdentidad,
+    UnidadDelAltaDeAdmin,
+)
+from minutas.identidad.aplicacion.verificador_de_identidad import VerificadorDeIdentidad
+from minutas.identidad.dominio.sesion import PoliticaDeSesiones
+from minutas.identidad.infraestructura.generador_de_tokens_seguro import GeneradorDeTokensSeguro
+from minutas.identidad.infraestructura.unidades_de_trabajo_sqlalchemy import (
+    UnidadDeIdentidadSQLAlchemy,
+    UnidadDelAltaDeAdminSQLAlchemy,
+)
+from minutas.identidad.infraestructura.verificador_de_google import (
+    CertificadosDeGoogle,
+    VerificadorDeGoogle,
+)
 from minutas.locales.aplicacion.actualizar_datos_del_local import ActualizarDatosDelLocal
 from minutas.locales.aplicacion.almacen_de_imagenes import AlmacenDeImagenes
 from minutas.locales.aplicacion.cambiar_hora_de_corte import CambiarHoraDeCorte
@@ -35,6 +62,8 @@ from minutas.locales.aplicacion.unidades_de_trabajo import (
     UnidadDeTrabajoDelDirectorio,
     UnidadDeTrabajoDelLocal,
 )
+from minutas.locales.dominio.errores import LocalNoEncontrado, SlugInvalido
+from minutas.locales.dominio.slug import Slug
 from minutas.locales.infraestructura.almacen_de_imagenes_en_disco import AlmacenDeImagenesEnDisco
 from minutas.locales.infraestructura.procesador_de_imagenes_con_pillow import (
     ProcesadorDeImagenesConPillow,
@@ -55,6 +84,11 @@ class Servicios:
     procesador_de_imagenes: ProcesadorDeImagenes
     almacen_de_imagenes: AlmacenDeImagenes
     lector_de_imagenes: LectorDeImagenes
+    crear_unidad_de_identidad: FabricaDeUnidadesDeIdentidad
+    crear_unidad_del_alta_de_admin: FabricaDeUnidadesDelAltaDeAdmin
+    verificador_de_identidad: VerificadorDeIdentidad
+    generador_de_tokens: GeneradorDeTokens
+    politica_de_sesiones: PoliticaDeSesiones
     cerrar: Callable[[], Awaitable[None]]
 
 
@@ -68,6 +102,18 @@ def crear_servicios(configuracion: Configuracion) -> Servicios:
     def crear_unidad_del_directorio() -> UnidadDeTrabajoDelDirectorio:
         return UnidadDelDirectorioSQLAlchemy(fabrica)
 
+    def crear_unidad_de_identidad() -> UnidadDeIdentidad:
+        return UnidadDeIdentidadSQLAlchemy(fabrica)
+
+    def crear_unidad_del_alta_de_admin(local_id: LocalId) -> UnidadDelAltaDeAdmin:
+        return UnidadDelAltaDeAdminSQLAlchemy(fabrica, local_id)
+
+    cliente_http = httpx.AsyncClient(timeout=10)
+
+    async def cerrar() -> None:
+        await cliente_http.aclose()
+        await motor.dispose()
+
     imagenes = AlmacenDeImagenesEnDisco(
         configuracion.directorio_de_imagenes, configuracion.url_de_imagenes
     )
@@ -78,10 +124,39 @@ def crear_servicios(configuracion: Configuracion) -> Servicios:
         procesador_de_imagenes=ProcesadorDeImagenesConPillow(),
         almacen_de_imagenes=imagenes,
         lector_de_imagenes=imagenes,
-        cerrar=motor.dispose,
+        crear_unidad_de_identidad=crear_unidad_de_identidad,
+        crear_unidad_del_alta_de_admin=crear_unidad_del_alta_de_admin,
+        verificador_de_identidad=VerificadorDeGoogle(
+            configuracion.google_client_id, CertificadosDeGoogle(cliente_http)
+        ),
+        generador_de_tokens=GeneradorDeTokensSeguro(),
+        politica_de_sesiones=PoliticaDeSesiones(
+            inactividad_maxima=configuracion.sesion_inactividad_maxima,
+            duracion_maxima=configuracion.sesion_duracion_maxima,
+        ),
+        cerrar=cerrar,
     )
 
 
+class LocalesDeLaPlataformaDesdeLocales:
+    """Puente entre contextos: Identidad pregunta por un slug y Locales lo resuelve.
+
+    Vive en la raíz de composición, el único lugar que importa los dos contextos.
+    """
+
+    def __init__(self, crear_unidad: FabricaDeUnidadesDelDirectorio) -> None:
+        self._crear_unidad = crear_unidad
+
+    async def obtener_local_id_por_slug(self, slug: str) -> LocalId:
+        """Un slug mal formado no es de ningún local: `LocalNoEncontrado`, como dice el puerto."""
+        try:
+            valido = Slug(slug)
+        except SlugInvalido as error:
+            raise LocalNoEncontrado(f"No hay un local con el slug '{slug}'") from error
+        async with self._crear_unidad() as unidad:
+            return await unidad.directorio.obtener_local_id_por_slug(valido)
+
+
 @dataclass(frozen=True, kw_only=True)
 class CasosDeUso:
     """Casos de uso ya armados: la API y la consola solo los ejecutan. No tienen estado."""
@@ -99,12 +174,20 @@ class CasosDeUso:
     reabrir: Reabrir
     subir_imagen_del_local: SubirImagenDelLocal
     obtener_local_del_panel: ObtenerLocalDelPanel
+    crear_nonce_de_login: CrearNonceDeLogin
+    iniciar_sesion_con_google: IniciarSesionConGoogle
+    obtener_sesion_vigente: ObtenerSesionVigente
+    cerrar_sesion: CerrarSesion
+    dar_de_alta_admin: DarDeAltaAdmin
+    revocar_sesiones: RevocarSesiones
+    purgar_sesiones_vencidas: PurgarSesionesVencidas
 
 
 def crear_casos_de_uso(servicios: Servicios) -> CasosDeUso:
     del_local = servicios.crear_unidad_del_local
     por_slug = LocalesPorSlug(servicios.crear_unidad_del_directorio, del_local)
     panel = PanelDelLocal(del_local, servicios.almacen_de_imagenes)
+    de_identidad = servicios.crear_unidad_de_identidad
     return CasosDeUso(
         dar_de_alta_local=DarDeAltaLocal(del_local),
         cambiar_slug=CambiarSlug(por_slug),
@@ -121,4 +204,21 @@ def crear_casos_de_uso(servicios: Servicios) -> CasosDeUso:
             panel, servicios.procesador_de_imagenes, servicios.almacen_de_imagenes
         ),
         obtener_local_del_panel=ObtenerLocalDelPanel(panel),
+        crear_nonce_de_login=CrearNonceDeLogin(servicios.generador_de_tokens),
+        iniciar_sesion_con_google=IniciarSesionConGoogle(
+            servicios.verificador_de_identidad,
+            servicios.generador_de_tokens,
+            de_identidad,
+            servicios.politica_de_sesiones,
+        ),
+        obtener_sesion_vigente=ObtenerSesionVigente(de_identidad, servicios.politica_de_sesiones),
+        cerrar_sesion=CerrarSesion(de_identidad),
+        dar_de_alta_admin=DarDeAltaAdmin(
+            LocalesDeLaPlataformaDesdeLocales(servicios.crear_unidad_del_directorio),
+            servicios.crear_unidad_del_alta_de_admin,
+        ),
+        revocar_sesiones=RevocarSesiones(de_identidad),
+        purgar_sesiones_vencidas=PurgarSesionesVencidas(
+            de_identidad, servicios.politica_de_sesiones
+        ),
     )
```

## Paso 4: Correr los tests y ver que pasan

Run: `uv run pytest tests/unitarios/test_arquitectura.py -v && uv run ruff check && uv run ruff format --check && uv run mypy && uv run pytest`
Expected: PASS, ruff y mypy limpios, y la suite completa en `418 passed`

## Paso 5: Commit

```bash
git add src/minutas/composicion.py tests/soporte/servicios_en_memoria.py tests/unitarios/test_arquitectura.py
git commit -m "feat(api): identidad en la raíz de composición" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```
