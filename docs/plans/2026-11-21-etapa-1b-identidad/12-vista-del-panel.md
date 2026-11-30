# Tarea 12: Vista del panel y casos de uso del admin que la devuelven

**Archivos:**
- Crear: `src/minutas/locales/aplicacion/panel_del_local.py`
- Crear: `src/minutas/locales/aplicacion/tipo_de_cierre.py`
- Crear: `src/minutas/locales/aplicacion/vista_del_panel.py`
- Modificar: `src/minutas/composicion.py`
- Modificar: `src/minutas/locales/aplicacion/actualizar_datos_del_local.py`
- Modificar: `src/minutas/locales/aplicacion/cambiar_hora_de_corte.py`
- Modificar: `src/minutas/locales/aplicacion/cerrar_manualmente.py`
- Modificar: `src/minutas/locales/aplicacion/obtener_local_del_panel.py`
- Modificar: `src/minutas/locales/aplicacion/reabrir.py`
- Modificar: `src/minutas/locales/aplicacion/reemplazar_horario.py`
- Modificar: `src/minutas/locales/aplicacion/subir_imagen_del_local.py`
- Modificar: `src/minutas/locales/aplicacion/vista_de_tienda.py`
- Borrar: `src/minutas/locales/aplicacion/modificar_local.py`
- Test: `tests/integracion/test_punta_a_punta.py`
- Test: `tests/unitarios/locales/test_casos_de_uso_del_panel.py`
- Test: `tests/unitarios/locales/test_vista_del_panel.py`

---

## Decisiones de diseño

**La vista:** `PanelDisponible` (todo lo que muestra el panel, ya calculado, con la versión) o `PanelSuspendido` (estado, slug y nombre, lo justo para el aviso), igual que la tienda. La variante la elige un `match` exhaustivo sobre el estado, con `assert_never`, como `crear_vista_de_tienda` en `main` (convención de mappers de modelos de lectura).
- Zona y hora de corte son las que rigen ahora (consolida la jornada); un cambio que todavía no rige se muestra en `cambio_pendiente`.

**`PanelDelLocal`:** lo que repiten los casos de uso del panel. `ver`, `modificar(local_id, esperada, ahora, cambio)` (obtener con la versión esperada, cambiar, guardar, confirmar y armar la vista con la versión nueva) y `asegurar_modificable` (lectura previa a un trabajo caro). Reemplaza a `modificar_local`.

**Cambios sobre el código de la 1a, pedidos por el diseño:**
- Los casos de uso del panel reciben la versión esperada y devuelven la vista; `ObtenerLocalDelPanel` devuelve la vista, no el `Local`.
- `SubirImagenDelLocal` chequea versión y suspensión **antes** de leer el archivo y de procesarlo con Pillow: recibe una función que lee el contenido y la llama recién después. Con una versión vieja o un local suspendido, no se recibe la imagen ni se gasta CPU; la escritura lo vuelve a chequear.

**`TipoDeCierre`** pasa a su propio módulo: la vista y `CerrarManualmente` lo usan, y así no hay un import circular.

---

## Paso 1: Escribir el test que falla

`tests/integracion/test_punta_a_punta.py` (cambios):

```diff
@@ -13,6 +13,8 @@ from minutas.api.app import crear_app
 from minutas.cli.__main__ import correr
 from minutas.compartido.infraestructura.configuracion import Configuracion
 from minutas.composicion import Servicios, crear_casos_de_uso, crear_servicios
+from minutas.locales.aplicacion.version_del_local import VersionDelLocal
+from minutas.locales.aplicacion.vista_del_panel import PanelDisponible
 from minutas.locales.dominio.dia_de_la_semana import DiaDeLaSemana
 from minutas.locales.dominio.franja_horaria import FranjaHoraria
 from minutas.locales.dominio.horario import Horario
@@ -31,6 +33,10 @@ def horario_de_todo_el_dia() -> Horario:
     return Horario(tuple(FranjaHoraria(dia, time(6), time(5, 59)) for dia in DiaDeLaSemana))
 
 
+async def leer_foto() -> bytes:
+    return foto()
+
+
 def foto() -> bytes:
     salida = io.BytesIO()
     Image.new("RGB", (1024, 1024), "blue").save(salida, format="PNG")
@@ -76,13 +82,18 @@ async def test_local_dado_de_alta_por_consola_abre_su_tienda_y_se_suspende(
     async with servicios.crear_unidad_del_directorio() as directorio:
         local_id = await directorio.directorio.obtener_local_id_por_slug(Slug("la-esquina"))
     ahora = servicios.reloj.ahora()
-    await casos.reemplazar_horario.ejecutar(local_id, horario_de_todo_el_dia(), ahora)
-    nombre = await casos.subir_imagen_del_local.ejecutar(local_id, TipoDeImagen.LOGO, foto())
+    horario = await casos.reemplazar_horario.ejecutar(
+        local_id, VersionDelLocal(0), horario_de_todo_el_dia(), ahora
+    )
+    panel = await casos.subir_imagen_del_local.ejecutar(
+        local_id, horario.version, TipoDeImagen.LOGO, leer_foto, ahora
+    )
+    assert isinstance(panel, PanelDisponible)
 
     tienda = (await cliente.get("/api/v1/tiendas/la-esquina")).json()
     assert tienda["abierto_ahora"] is True
     assert tienda["whatsapp"] == "5493515123456"
-    assert tienda["logo_url"] == f"/api/v1/imagenes/{nombre}"
+    assert tienda["logo_url"] == panel.logo_url
     logo = await cliente.get(tienda["logo_url"])
     assert logo.status_code == 200
     assert Image.open(io.BytesIO(logo.content)).size == (512, 512)
```

`tests/unitarios/locales/test_casos_de_uso_del_panel.py` (cambios):

```diff
@@ -1,3 +1,4 @@
+from collections.abc import Awaitable, Callable
 from dataclasses import replace
 from datetime import UTC, date, datetime, time
 
@@ -5,15 +6,29 @@ import pytest
 
 from minutas.locales.aplicacion.actualizar_datos_del_local import ActualizarDatosDelLocal
 from minutas.locales.aplicacion.cambiar_hora_de_corte import CambiarHoraDeCorte
-from minutas.locales.aplicacion.cerrar_manualmente import CerrarManualmente, TipoDeCierre
+from minutas.locales.aplicacion.cerrar_manualmente import CerrarManualmente
 from minutas.locales.aplicacion.dar_de_alta_local import DarDeAltaLocal
 from minutas.locales.aplicacion.obtener_local_del_panel import ObtenerLocalDelPanel
+from minutas.locales.aplicacion.panel_del_local import PanelDelLocal
 from minutas.locales.aplicacion.reabrir import Reabrir
 from minutas.locales.aplicacion.reemplazar_horario import ReemplazarHorario
 from minutas.locales.aplicacion.subir_imagen_del_local import SubirImagenDelLocal
-from minutas.locales.dominio.cierre_manual import CierreHastaNuevoAviso, CierrePorJornada, SinCierre
+from minutas.locales.aplicacion.tipo_de_cierre import TipoDeCierre
+from minutas.locales.aplicacion.version_del_local import VersionDelLocal
+from minutas.locales.aplicacion.vista_del_panel import (
+    CambioPendiente,
+    CierreDelPanel,
+    PanelDisponible,
+    PanelSuspendido,
+    VistaDelPanel,
+)
+from minutas.locales.dominio.cierre_manual import SinCierre
 from minutas.locales.dominio.dia_de_la_semana import DiaDeLaSemana
-from minutas.locales.dominio.errores import FranjaCortaLaHoraDeCorte, LocalSuspendido
+from minutas.locales.dominio.errores import (
+    FranjaCortaLaHoraDeCorte,
+    LocalModificadoEnParalelo,
+    LocalSuspendido,
+)
 from minutas.locales.dominio.franja_horaria import FranjaHoraria
 from minutas.locales.dominio.horario import Horario
 from minutas.locales.dominio.imagen import TipoDeImagen
@@ -26,6 +41,7 @@ from soporte.locales_en_memoria import BaseDeLocalesEnMemoria
 
 # Viernes 6/11/2026 a las 21:00 en Buenos Aires.
 AHORA = datetime(2026, 11, 7, 0, 0, tzinfo=UTC)
+V0 = VersionDelLocal(0)
 
 
 @pytest.fixture
@@ -33,6 +49,16 @@ def base() -> BaseDeLocalesEnMemoria:
     return BaseDeLocalesEnMemoria()
 
 
+@pytest.fixture
+def almacen() -> AlmacenDeImagenesEnMemoria:
+    return AlmacenDeImagenesEnMemoria()
+
+
+@pytest.fixture
+def panel(base: BaseDeLocalesEnMemoria, almacen: AlmacenDeImagenesEnMemoria) -> PanelDelLocal:
+    return PanelDelLocal(base.crear_unidad_del_local, almacen)
+
+
 @pytest.fixture
 async def local(base: BaseDeLocalesEnMemoria) -> Local:
     return await DarDeAltaLocal(base.crear_unidad_del_local).ejecutar(
@@ -40,84 +66,125 @@ async def local(base: BaseDeLocalesEnMemoria) -> Local:
     )
 
 
-async def test_actualizar_datos_guarda_e_incrementa_la_version(
-    base: BaseDeLocalesEnMemoria, local: Local
+def disponible(vista: VistaDelPanel) -> PanelDisponible:
+    assert isinstance(vista, PanelDisponible)
+    return vista
+
+
+async def test_actualizar_datos_guarda_y_devuelve_la_vista_con_la_version_nueva(
+    base: BaseDeLocalesEnMemoria, panel: PanelDelLocal, local: Local
 ) -> None:
     datos = replace(local.datos, nombre="La Esquina de Ana")
 
-    await ActualizarDatosDelLocal(base.crear_unidad_del_local).ejecutar(local.id, datos)
+    vista = await ActualizarDatosDelLocal(panel).ejecutar(local.id, V0, datos, AHORA)
 
+    assert disponible(vista).nombre == "La Esquina de Ana"
+    assert vista.version == VersionDelLocal(1)
     assert base.locales[local.id].datos == datos
-    assert base.versiones[local.id] == 1
+
+
+async def test_modificar_con_una_version_vieja_no_guarda_nada(
+    base: BaseDeLocalesEnMemoria, panel: PanelDelLocal, local: Local
+) -> None:
+    datos = replace(local.datos, nombre="Pisado")
+    await ActualizarDatosDelLocal(panel).ejecutar(local.id, V0, local.datos, AHORA)
+
+    with pytest.raises(LocalModificadoEnParalelo):
+        await ActualizarDatosDelLocal(panel).ejecutar(local.id, V0, datos, AHORA)
+    assert base.locales[local.id].datos.nombre == "La Esquina"
 
 
 async def test_reemplazar_horario_invalido_no_guarda_nada(
-    base: BaseDeLocalesEnMemoria, local: Local
+    base: BaseDeLocalesEnMemoria, panel: PanelDelLocal, local: Local
 ) -> None:
     horario = Horario((FranjaHoraria(DiaDeLaSemana.LUNES, time(20), time(9)),))
 
     with pytest.raises(FranjaCortaLaHoraDeCorte):
-        await ReemplazarHorario(base.crear_unidad_del_local).ejecutar(local.id, horario, AHORA)
+        await ReemplazarHorario(panel).ejecutar(local.id, V0, horario, AHORA)
 
     assert base.locales[local.id].horario == Horario.vacio()
 
 
-async def test_cambiar_hora_de_corte_queda_pendiente(
-    base: BaseDeLocalesEnMemoria, local: Local
+async def test_cambiar_hora_de_corte_se_ve_como_cambio_pendiente(
+    panel: PanelDelLocal, local: Local
 ) -> None:
-    await CambiarHoraDeCorte(base.crear_unidad_del_local).ejecutar(local.id, time(5), AHORA)
+    vista = disponible(await CambiarHoraDeCorte(panel).ejecutar(local.id, V0, time(5), AHORA))
 
-    assert base.locales[local.id].jornada.cortes() == (time(6), time(5))
+    assert vista.hora_de_corte == time(6)
+    assert vista.cambio_pendiente == CambioPendiente(
+        zona_horaria="America/Argentina/Buenos_Aires",
+        hora_de_corte=time(5),
+        desde_jornada=date(2026, 11, 7),
+    )
 
 
 @pytest.mark.parametrize(
-    ("tipo", "cierre"),
-    [
-        (TipoDeCierre.POR_HOY, CierrePorJornada(date(2026, 11, 6))),
-        (TipoDeCierre.HASTA_NUEVO_AVISO, CierreHastaNuevoAviso()),
-    ],
+    ("tipo", "jornada"),
+    [(TipoDeCierre.POR_HOY, date(2026, 11, 6)), (TipoDeCierre.HASTA_NUEVO_AVISO, None)],
 )
 async def test_cerrar_manualmente_y_reabrir(
     base: BaseDeLocalesEnMemoria,
+    panel: PanelDelLocal,
     local: Local,
     tipo: TipoDeCierre,
-    cierre: CierrePorJornada | CierreHastaNuevoAviso,
+    jornada: date | None,
 ) -> None:
-    await CerrarManualmente(base.crear_unidad_del_local).ejecutar(local.id, tipo, AHORA)
-    assert base.locales[local.id].cierre_manual == cierre
+    cerrado = disponible(await CerrarManualmente(panel).ejecutar(local.id, V0, tipo, AHORA))
+    assert cerrado.cierre_manual == CierreDelPanel(tipo=tipo, jornada=jornada)
 
-    await Reabrir(base.crear_unidad_del_local).ejecutar(local.id)
+    reabierto = disponible(await Reabrir(panel).ejecutar(local.id, cerrado.version, AHORA))
+    assert reabierto.cierre_manual is None
     assert base.locales[local.id].cierre_manual == SinCierre()
 
 
 async def test_subir_imagen_la_procesa_con_las_medidas_del_tipo_y_la_guarda(
-    base: BaseDeLocalesEnMemoria, local: Local
+    panel: PanelDelLocal, almacen: AlmacenDeImagenesEnMemoria, local: Local
 ) -> None:
-    almacen = AlmacenDeImagenesEnMemoria()
-    subir = SubirImagenDelLocal(base.crear_unidad_del_local, ProcesadorDeImagenesFalso(), almacen)
+    subir = SubirImagenDelLocal(panel, ProcesadorDeImagenesFalso(), almacen)
+
+    vista = disponible(await subir.ejecutar(local.id, V0, TipoDeImagen.LOGO, leer(b"foto"), AHORA))
+
+    [(nombre, contenido)] = almacen.imagenes.items()
+    assert contenido == b"webp 512x512:foto"
+    assert vista.logo_url == almacen.obtener_url_publica(nombre)
+
+
+def leer(contenido: bytes) -> Callable[[], Awaitable[bytes]]:
+    async def lector() -> bytes:
+        return contenido
+
+    return lector
 
-    nombre = await subir.ejecutar(local.id, TipoDeImagen.LOGO, b"foto")
 
-    assert almacen.imagenes == {nombre: b"webp 512x512:foto"}
-    assert base.locales[local.id].imagenes == {TipoDeImagen.LOGO: nombre}
+async def sin_leer() -> bytes:
+    raise AssertionError("Con el local suspendido no se lee la imagen")
 
 
-async def test_subir_imagen_a_un_local_suspendido_falla_sin_guardar_el_archivo(
-    base: BaseDeLocalesEnMemoria, local: Local
+class ProcesadorQueNoDebeUsarse:
+    async def procesar(self, contenido: bytes, medidas_maximas: object) -> bytes:
+        raise AssertionError("Con el local suspendido no se procesa la imagen")
+
+
+async def test_subir_imagen_a_un_local_suspendido_falla_antes_de_leerla_y_procesarla(
+    base: BaseDeLocalesEnMemoria,
+    panel: PanelDelLocal,
+    almacen: AlmacenDeImagenesEnMemoria,
+    local: Local,
 ) -> None:
     base.locales[local.id].suspender()
-    almacen = AlmacenDeImagenesEnMemoria()
-    subir = SubirImagenDelLocal(base.crear_unidad_del_local, ProcesadorDeImagenesFalso(), almacen)
+    subir = SubirImagenDelLocal(panel, ProcesadorQueNoDebeUsarse(), almacen)
 
     with pytest.raises(LocalSuspendido):
-        await subir.ejecutar(local.id, TipoDeImagen.PORTADA, b"foto")
+        await subir.ejecutar(local.id, V0, TipoDeImagen.PORTADA, sin_leer, AHORA)
 
     assert almacen.imagenes == {}
 
 
-async def test_obtener_local_del_panel_devuelve_el_local(
-    base: BaseDeLocalesEnMemoria, local: Local
+async def test_obtener_local_del_panel_suspendido_devuelve_solo_el_aviso(
+    base: BaseDeLocalesEnMemoria, panel: PanelDelLocal, local: Local
 ) -> None:
-    leido = await ObtenerLocalDelPanel(base.crear_unidad_del_local).ejecutar(local.id)
+    base.locales[local.id].suspender()
+
+    vista = await ObtenerLocalDelPanel(panel).ejecutar(local.id, AHORA)
 
-    assert leido.slug == local.slug
+    assert vista == PanelSuspendido(version=V0, slug="la-esquina", nombre="La Esquina")
```

`tests/unitarios/locales/test_vista_del_panel.py`:

```python
from datetime import UTC, date, datetime, time

from minutas.locales.aplicacion.version_del_local import VersionDelLocal
from minutas.locales.aplicacion.vista_del_panel import (
    CambioPendiente,
    PanelDisponible,
    VistaDelPanel,
    crear_vista_del_panel,
)
from minutas.locales.dominio.local import Local, crear_local
from minutas.locales.dominio.modalidad import Modalidad
from minutas.locales.dominio.slug import Slug
from minutas.locales.dominio.whatsapp import Whatsapp
from minutas.locales.dominio.zona_horaria import ZonaHoraria

# Viernes 6/11/2026 a las 21:00 en Buenos Aires.
AHORA = datetime(2026, 11, 7, 0, 0, tzinfo=UTC)


def local() -> Local:
    return crear_local(
        Slug("la-esquina"), "La Esquina", Whatsapp("5493515123456"), frozenset(Modalidad)
    )


def vista(de: Local, ahora: datetime = AHORA) -> PanelDisponible:
    creada: VistaDelPanel = crear_vista_del_panel(de, VersionDelLocal(4), ahora, str)
    assert isinstance(creada, PanelDisponible)
    return creada


def test_crear_vista_sin_cambios_ni_cierre() -> None:
    panel = vista(local())

    assert panel.version == VersionDelLocal(4)
    assert panel.zona_horaria == "America/Argentina/Buenos_Aires"
    assert panel.hora_de_corte == time(6)
    assert panel.cambio_pendiente is None
    assert panel.cierre_manual is None
    assert panel.logo_url is None
    assert panel.abierto_ahora is False
    assert panel.proxima_apertura is None


def test_crear_vista_muestra_el_cambio_de_zona_pendiente() -> None:
    con_cambio = local()
    con_cambio.cambiar_zona_horaria(ZonaHoraria("America/Santiago"), AHORA)

    panel = vista(con_cambio)

    assert panel.zona_horaria == "America/Argentina/Buenos_Aires"
    assert panel.cambio_pendiente == CambioPendiente(
        zona_horaria="America/Santiago", hora_de_corte=time(6), desde_jornada=date(2026, 11, 7)
    )


def test_crear_vista_no_muestra_como_pendiente_un_cambio_que_ya_rige() -> None:
    con_cambio = local()
    con_cambio.cambiar_zona_horaria(ZonaHoraria("America/Santiago"), AHORA)

    panel = vista(con_cambio, datetime(2026, 11, 8, 12, 0, tzinfo=UTC))

    assert panel.zona_horaria == "America/Santiago"
    assert panel.cambio_pendiente is None
```

## Paso 2: Correr el test y ver que falla

Run: `uv run pytest tests/integracion/test_punta_a_punta.py tests/unitarios/locales/test_casos_de_uso_del_panel.py tests/unitarios/locales/test_vista_del_panel.py -v`
Expected: FAIL con `ModuleNotFoundError: No module named 'minutas.locales.aplicacion.vista_del_panel'`

## Paso 3: Implementación

`src/minutas/composicion.py` (cambios):

```diff
@@ -22,6 +22,7 @@ from minutas.locales.aplicacion.lector_de_imagenes import LectorDeImagenes
 from minutas.locales.aplicacion.locales_por_slug import LocalesPorSlug
 from minutas.locales.aplicacion.obtener_local_del_panel import ObtenerLocalDelPanel
 from minutas.locales.aplicacion.obtener_tienda import ObtenerTienda
+from minutas.locales.aplicacion.panel_del_local import PanelDelLocal
 from minutas.locales.aplicacion.procesador_de_imagenes import ProcesadorDeImagenes
 from minutas.locales.aplicacion.reabrir import Reabrir
 from minutas.locales.aplicacion.reactivar_local import ReactivarLocal
@@ -103,6 +104,7 @@ class CasosDeUso:
 def crear_casos_de_uso(servicios: Servicios) -> CasosDeUso:
     del_local = servicios.crear_unidad_del_local
     por_slug = LocalesPorSlug(servicios.crear_unidad_del_directorio, del_local)
+    panel = PanelDelLocal(del_local, servicios.almacen_de_imagenes)
     return CasosDeUso(
         dar_de_alta_local=DarDeAltaLocal(del_local),
         cambiar_slug=CambiarSlug(por_slug),
@@ -110,13 +112,13 @@ def crear_casos_de_uso(servicios: Servicios) -> CasosDeUso:
         suspender_local=SuspenderLocal(por_slug),
         reactivar_local=ReactivarLocal(por_slug),
         obtener_tienda=ObtenerTienda(por_slug, servicios.almacen_de_imagenes),
-        actualizar_datos_del_local=ActualizarDatosDelLocal(del_local),
-        reemplazar_horario=ReemplazarHorario(del_local),
-        cambiar_hora_de_corte=CambiarHoraDeCorte(del_local),
-        cerrar_manualmente=CerrarManualmente(del_local),
-        reabrir=Reabrir(del_local),
+        actualizar_datos_del_local=ActualizarDatosDelLocal(panel),
+        reemplazar_horario=ReemplazarHorario(panel),
+        cambiar_hora_de_corte=CambiarHoraDeCorte(panel),
+        cerrar_manualmente=CerrarManualmente(panel),
+        reabrir=Reabrir(panel),
         subir_imagen_del_local=SubirImagenDelLocal(
-            del_local, servicios.procesador_de_imagenes, servicios.almacen_de_imagenes
+            panel, servicios.procesador_de_imagenes, servicios.almacen_de_imagenes
         ),
-        obtener_local_del_panel=ObtenerLocalDelPanel(del_local),
+        obtener_local_del_panel=ObtenerLocalDelPanel(panel),
     )
```

`src/minutas/locales/aplicacion/actualizar_datos_del_local.py` (cambios):

```diff
@@ -1,17 +1,21 @@
 """Caso de uso del admin: reemplazar los datos editables de su local."""
 
+from datetime import datetime
+
 from minutas.compartido.dominio.local_id import LocalId
-from minutas.locales.aplicacion.modificar_local import modificar_local
-from minutas.locales.aplicacion.unidades_de_trabajo import FabricaDeUnidadesDelLocal
+from minutas.locales.aplicacion.panel_del_local import PanelDelLocal
+from minutas.locales.aplicacion.version_del_local import VersionDelLocal
+from minutas.locales.aplicacion.vista_del_panel import VistaDelPanel
 from minutas.locales.dominio.datos_del_local import DatosDelLocal
-from minutas.locales.dominio.local import Local
 
 
 class ActualizarDatosDelLocal:
-    def __init__(self, crear_unidad: FabricaDeUnidadesDelLocal) -> None:
-        self._crear_unidad = crear_unidad
+    def __init__(self, panel: PanelDelLocal) -> None:
+        self._panel = panel
 
-    async def ejecutar(self, local_id: LocalId, datos: DatosDelLocal) -> Local:
-        return await modificar_local(
-            self._crear_unidad, local_id, lambda local: local.actualizar_datos(datos)
+    async def ejecutar(
+        self, local_id: LocalId, esperada: VersionDelLocal, datos: DatosDelLocal, ahora: datetime
+    ) -> VistaDelPanel:
+        return await self._panel.modificar(
+            local_id, esperada, ahora, lambda local: local.actualizar_datos(datos)
         )
```

`src/minutas/locales/aplicacion/cambiar_hora_de_corte.py` (cambios):

```diff
@@ -3,16 +3,18 @@
 from datetime import datetime, time
 
 from minutas.compartido.dominio.local_id import LocalId
-from minutas.locales.aplicacion.modificar_local import modificar_local
-from minutas.locales.aplicacion.unidades_de_trabajo import FabricaDeUnidadesDelLocal
-from minutas.locales.dominio.local import Local
+from minutas.locales.aplicacion.panel_del_local import PanelDelLocal
+from minutas.locales.aplicacion.version_del_local import VersionDelLocal
+from minutas.locales.aplicacion.vista_del_panel import VistaDelPanel
 
 
 class CambiarHoraDeCorte:
-    def __init__(self, crear_unidad: FabricaDeUnidadesDelLocal) -> None:
-        self._crear_unidad = crear_unidad
+    def __init__(self, panel: PanelDelLocal) -> None:
+        self._panel = panel
 
-    async def ejecutar(self, local_id: LocalId, corte: time, ahora: datetime) -> Local:
-        return await modificar_local(
-            self._crear_unidad, local_id, lambda local: local.cambiar_hora_de_corte(corte, ahora)
+    async def ejecutar(
+        self, local_id: LocalId, esperada: VersionDelLocal, corte: time, ahora: datetime
+    ) -> VistaDelPanel:
+        return await self._panel.modificar(
+            local_id, esperada, ahora, lambda local: local.cambiar_hora_de_corte(corte, ahora)
         )
```

`src/minutas/locales/aplicacion/cerrar_manualmente.py` (cambios):

```diff
@@ -2,19 +2,15 @@
 
 from collections.abc import Callable
 from datetime import datetime
-from enum import StrEnum
 
 from minutas.compartido.dominio.local_id import LocalId
-from minutas.locales.aplicacion.modificar_local import modificar_local
-from minutas.locales.aplicacion.unidades_de_trabajo import FabricaDeUnidadesDelLocal
+from minutas.locales.aplicacion.panel_del_local import PanelDelLocal
+from minutas.locales.aplicacion.tipo_de_cierre import TipoDeCierre
+from minutas.locales.aplicacion.version_del_local import VersionDelLocal
+from minutas.locales.aplicacion.vista_del_panel import VistaDelPanel
 from minutas.locales.dominio.local import Local
 
 
-class TipoDeCierre(StrEnum):
-    POR_HOY = "por_hoy"
-    HASTA_NUEVO_AVISO = "hasta_nuevo_aviso"
-
-
 def _cerrar_por_hoy(local: Local, ahora: datetime) -> None:
     local.cerrar_por_hoy(ahora)
 
@@ -30,10 +26,12 @@ CIERRES_POR_TIPO: dict[TipoDeCierre, Callable[[Local, datetime], None]] = {
 
 
 class CerrarManualmente:
-    def __init__(self, crear_unidad: FabricaDeUnidadesDelLocal) -> None:
-        self._crear_unidad = crear_unidad
-
-    async def ejecutar(self, local_id: LocalId, tipo: TipoDeCierre, ahora: datetime) -> Local:
-        return await modificar_local(
-            self._crear_unidad, local_id, lambda local: CIERRES_POR_TIPO[tipo](local, ahora)
+    def __init__(self, panel: PanelDelLocal) -> None:
+        self._panel = panel
+
+    async def ejecutar(
+        self, local_id: LocalId, esperada: VersionDelLocal, tipo: TipoDeCierre, ahora: datetime
+    ) -> VistaDelPanel:
+        return await self._panel.modificar(
+            local_id, esperada, ahora, lambda local: CIERRES_POR_TIPO[tipo](local, ahora)
         )
```

`src/minutas/locales/aplicacion/modificar_local.py`: borrarlo (`git rm src/minutas/locales/aplicacion/modificar_local.py`).

`src/minutas/locales/aplicacion/obtener_local_del_panel.py` (cambios):

```diff
@@ -1,14 +1,15 @@
-"""Consulta del admin: su local completo. Sin entrada HTTP hasta la etapa 1b."""
+"""Consulta del admin: su local como lo muestra el panel, con la versión para el `ETag`."""
+
+from datetime import datetime
 
 from minutas.compartido.dominio.local_id import LocalId
-from minutas.locales.aplicacion.unidades_de_trabajo import FabricaDeUnidadesDelLocal
-from minutas.locales.dominio.local import Local
+from minutas.locales.aplicacion.panel_del_local import PanelDelLocal
+from minutas.locales.aplicacion.vista_del_panel import VistaDelPanel
 
 
 class ObtenerLocalDelPanel:
-    def __init__(self, crear_unidad: FabricaDeUnidadesDelLocal) -> None:
-        self._crear_unidad = crear_unidad
+    def __init__(self, panel: PanelDelLocal) -> None:
+        self._panel = panel
 
-    async def ejecutar(self, local_id: LocalId) -> Local:
-        async with self._crear_unidad(local_id) as unidad:
-            return await unidad.locales.obtener()
+    async def ejecutar(self, local_id: LocalId, ahora: datetime) -> VistaDelPanel:
+        return await self._panel.ver(local_id, ahora)
```

`src/minutas/locales/aplicacion/panel_del_local.py`:

```python
"""Lo que repiten los casos de uso del panel: leer o modificar el local y armar su vista."""

from collections.abc import Callable
from datetime import datetime

from minutas.compartido.dominio.local_id import LocalId
from minutas.locales.aplicacion.almacen_de_imagenes import AlmacenDeImagenes
from minutas.locales.aplicacion.unidades_de_trabajo import FabricaDeUnidadesDelLocal
from minutas.locales.aplicacion.version_del_local import VersionDelLocal
from minutas.locales.aplicacion.vista_del_panel import VistaDelPanel, crear_vista_del_panel
from minutas.locales.dominio.local import Local


class PanelDelLocal:
    def __init__(self, crear_unidad: FabricaDeUnidadesDelLocal, almacen: AlmacenDeImagenes) -> None:
        self._crear_unidad = crear_unidad
        self._almacen = almacen

    async def ver(self, local_id: LocalId, ahora: datetime) -> VistaDelPanel:
        async with self._crear_unidad(local_id) as unidad:
            local = await unidad.locales.obtener()
            version = unidad.locales.version()
        return self._vista(local, version, ahora)

    async def asegurar_modificable(self, local_id: LocalId, esperada: VersionDelLocal) -> None:
        """Lectura previa a un trabajo caro (procesar una imagen): versión y suspensión."""
        async with self._crear_unidad(local_id) as unidad:
            local = await unidad.locales.obtener(esperada)
        local.asegurar_modificable()

    async def modificar(
        self,
        local_id: LocalId,
        esperada: VersionDelLocal,
        ahora: datetime,
        cambio: Callable[[Local], object],
    ) -> VistaDelPanel:
        """Aplica el cambio en una transacción si el local sigue en la versión que vio el panel."""
        async with self._crear_unidad(local_id) as unidad:
            local = await unidad.locales.obtener(esperada)
            cambio(local)
            await unidad.locales.guardar(local)
            await unidad.confirmar()
            version = unidad.locales.version()
        return self._vista(local, version, ahora)

    def _vista(self, local: Local, version: VersionDelLocal, ahora: datetime) -> VistaDelPanel:
        return crear_vista_del_panel(local, version, ahora, self._almacen.obtener_url_publica)
```

`src/minutas/locales/aplicacion/reabrir.py` (cambios):

```diff
@@ -1,14 +1,19 @@
 """Caso de uso del admin: quitar el cierre manual, vigente o no."""
 
+from datetime import datetime
+
 from minutas.compartido.dominio.local_id import LocalId
-from minutas.locales.aplicacion.modificar_local import modificar_local
-from minutas.locales.aplicacion.unidades_de_trabajo import FabricaDeUnidadesDelLocal
+from minutas.locales.aplicacion.panel_del_local import PanelDelLocal
+from minutas.locales.aplicacion.version_del_local import VersionDelLocal
+from minutas.locales.aplicacion.vista_del_panel import VistaDelPanel
 from minutas.locales.dominio.local import Local
 
 
 class Reabrir:
-    def __init__(self, crear_unidad: FabricaDeUnidadesDelLocal) -> None:
-        self._crear_unidad = crear_unidad
+    def __init__(self, panel: PanelDelLocal) -> None:
+        self._panel = panel
 
-    async def ejecutar(self, local_id: LocalId) -> Local:
-        return await modificar_local(self._crear_unidad, local_id, Local.reabrir)
+    async def ejecutar(
+        self, local_id: LocalId, esperada: VersionDelLocal, ahora: datetime
+    ) -> VistaDelPanel:
+        return await self._panel.modificar(local_id, esperada, ahora, Local.reabrir)
```

`src/minutas/locales/aplicacion/reemplazar_horario.py` (cambios):

```diff
@@ -1,19 +1,21 @@
-"""Caso de uso del admin: reemplazar la semana completa de franjas."""
+"""Caso de uso del admin: reemplazar las franjas de toda la semana."""
 
 from datetime import datetime
 
 from minutas.compartido.dominio.local_id import LocalId
-from minutas.locales.aplicacion.modificar_local import modificar_local
-from minutas.locales.aplicacion.unidades_de_trabajo import FabricaDeUnidadesDelLocal
+from minutas.locales.aplicacion.panel_del_local import PanelDelLocal
+from minutas.locales.aplicacion.version_del_local import VersionDelLocal
+from minutas.locales.aplicacion.vista_del_panel import VistaDelPanel
 from minutas.locales.dominio.horario import Horario
-from minutas.locales.dominio.local import Local
 
 
 class ReemplazarHorario:
-    def __init__(self, crear_unidad: FabricaDeUnidadesDelLocal) -> None:
-        self._crear_unidad = crear_unidad
+    def __init__(self, panel: PanelDelLocal) -> None:
+        self._panel = panel
 
-    async def ejecutar(self, local_id: LocalId, horario: Horario, ahora: datetime) -> Local:
-        return await modificar_local(
-            self._crear_unidad, local_id, lambda local: local.reemplazar_horario(horario, ahora)
+    async def ejecutar(
+        self, local_id: LocalId, esperada: VersionDelLocal, horario: Horario, ahora: datetime
+    ) -> VistaDelPanel:
+        return await self._panel.modificar(
+            local_id, esperada, ahora, lambda local: local.reemplazar_horario(horario, ahora)
         )
```

`src/minutas/locales/aplicacion/subir_imagen_del_local.py` (cambios):

```diff
@@ -1,34 +1,43 @@
-"""Caso de uso del admin: subir el logo o la portada. Sin entrada HTTP hasta la etapa 1b."""
+"""Caso de uso del admin: subir el logo o la portada."""
+
+from collections.abc import Awaitable, Callable
+from datetime import datetime
 
 from minutas.compartido.dominio.local_id import LocalId
 from minutas.locales.aplicacion.almacen_de_imagenes import AlmacenDeImagenes
+from minutas.locales.aplicacion.panel_del_local import PanelDelLocal
 from minutas.locales.aplicacion.procesador_de_imagenes import ProcesadorDeImagenes
-from minutas.locales.aplicacion.unidades_de_trabajo import FabricaDeUnidadesDelLocal
-from minutas.locales.dominio.imagen import NombreDeImagen, TipoDeImagen
+from minutas.locales.aplicacion.version_del_local import VersionDelLocal
+from minutas.locales.aplicacion.vista_del_panel import VistaDelPanel
+from minutas.locales.dominio.imagen import TipoDeImagen
 
 
 class SubirImagenDelLocal:
     def __init__(
-        self,
-        crear_unidad: FabricaDeUnidadesDelLocal,
-        procesador: ProcesadorDeImagenes,
-        almacen: AlmacenDeImagenes,
+        self, panel: PanelDelLocal, procesador: ProcesadorDeImagenes, almacen: AlmacenDeImagenes
     ) -> None:
-        self._crear_unidad = crear_unidad
+        self._panel = panel
         self._procesador = procesador
         self._almacen = almacen
 
     async def ejecutar(
-        self, local_id: LocalId, tipo: TipoDeImagen, contenido: bytes
-    ) -> NombreDeImagen:
-        """Procesa fuera de la transacción. Si la transacción falla, el archivo queda huérfano:
-        es aceptable, porque el nombre nunca se reutiliza."""
+        self,
+        local_id: LocalId,
+        esperada: VersionDelLocal,
+        tipo: TipoDeImagen,
+        leer_contenido: Callable[[], Awaitable[bytes]],
+        ahora: datetime,
+    ) -> VistaDelPanel:
+        """Primero la versión y la suspensión, después leer el archivo y procesarlo: con una
+        versión vieja o un local suspendido no se recibe la imagen ni se gasta CPU en Pillow.
+
+        La escritura los vuelve a chequear, por si cambiaron mientras se procesaba. Si la
+        transacción falla, el archivo queda huérfano: es aceptable, el nombre no se repite.
+        """
+        await self._panel.asegurar_modificable(local_id, esperada)
+        contenido = await leer_contenido()
         procesada = await self._procesador.procesar(contenido, tipo.medidas_maximas)
-        async with self._crear_unidad(local_id) as unidad:
-            local = await unidad.locales.obtener()
-            local.asegurar_modificable()
-            nombre = await self._almacen.guardar(procesada)
-            local.cambiar_imagen(tipo, nombre)
-            await unidad.locales.guardar(local)
-            await unidad.confirmar()
-        return nombre
+        nombre = await self._almacen.guardar(procesada)
+        return await self._panel.modificar(
+            local_id, esperada, ahora, lambda local: local.cambiar_imagen(tipo, nombre)
+        )
```

`src/minutas/locales/aplicacion/tipo_de_cierre.py`:

```python
"""Los dos cierres que elige el admin, como los nombra el panel."""

from enum import StrEnum


class TipoDeCierre(StrEnum):
    POR_HOY = "por_hoy"
    HASTA_NUEVO_AVISO = "hasta_nuevo_aviso"
```

`src/minutas/locales/aplicacion/vista_de_tienda.py` (cambios):

```diff
@@ -41,7 +41,7 @@ class TiendaNoDisponible:
 type VistaDeTienda = TiendaDisponible | TiendaNoDisponible
 
 
-def _url(local: Local, tipo: TipoDeImagen, url_de: UrlDeImagen) -> str | None:
+def url_de_imagen(local: Local, tipo: TipoDeImagen, url_de: UrlDeImagen) -> str | None:
     nombre = local.imagenes.get(tipo)
     return None if nombre is None else url_de(nombre)
 
@@ -58,8 +58,8 @@ def _disponible(local: Local, ahora: datetime, url_de: UrlDeImagen) -> TiendaDis
         modalidades=tuple(sorted(datos.modalidades)),
         zona_horaria=local.zona_horaria_en(ahora).nombre,
         franjas=local.horario.franjas,
-        logo_url=_url(local, TipoDeImagen.LOGO, url_de),
-        portada_url=_url(local, TipoDeImagen.PORTADA, url_de),
+        logo_url=url_de_imagen(local, TipoDeImagen.LOGO, url_de),
+        portada_url=url_de_imagen(local, TipoDeImagen.PORTADA, url_de),
         abierto_ahora=local.esta_abierto(ahora),
         proxima_apertura=local.proxima_apertura(ahora),
     )
```

`src/minutas/locales/aplicacion/vista_del_panel.py`:

```python
"""Modelo de lectura del panel: el local como lo ve su admin, ya calculado, con su versión."""

from dataclasses import dataclass
from datetime import date, datetime, time
from typing import assert_never

from minutas.locales.aplicacion.tipo_de_cierre import TipoDeCierre
from minutas.locales.aplicacion.version_del_local import VersionDelLocal
from minutas.locales.aplicacion.vista_de_tienda import UrlDeImagen, url_de_imagen
from minutas.locales.dominio.cierre_manual import (
    CierreHastaNuevoAviso,
    CierreManual,
    CierrePorJornada,
    SinCierre,
)
from minutas.locales.dominio.estado_del_local import Activo, Suspendido
from minutas.locales.dominio.franja_horaria import FranjaHoraria
from minutas.locales.dominio.imagen import TipoDeImagen
from minutas.locales.dominio.jornada import Jornada
from minutas.locales.dominio.local import Local
from minutas.locales.dominio.modalidad import Modalidad


@dataclass(frozen=True, slots=True, kw_only=True)
class CambioPendiente:
    zona_horaria: str
    hora_de_corte: time
    desde_jornada: date


@dataclass(frozen=True, slots=True, kw_only=True)
class CierreDelPanel:
    tipo: TipoDeCierre
    jornada: date | None


@dataclass(frozen=True, slots=True, kw_only=True)
class PanelDisponible:
    version: VersionDelLocal
    slug: str
    nombre: str
    descripcion: str | None
    direccion: str | None
    whatsapp: str
    color: str
    modalidades: tuple[Modalidad, ...]
    zona_horaria: str
    hora_de_corte: time
    cambio_pendiente: CambioPendiente | None
    franjas: tuple[FranjaHoraria, ...]
    cierre_manual: CierreDelPanel | None
    logo_url: str | None
    portada_url: str | None
    abierto_ahora: bool
    proxima_apertura: datetime | None


@dataclass(frozen=True, slots=True, kw_only=True)
class PanelSuspendido:
    """Lo justo para el aviso: el admin entra, pero no puede modificar nada."""

    version: VersionDelLocal
    slug: str
    nombre: str


type VistaDelPanel = PanelDisponible | PanelSuspendido


def cierre_del_panel(cierre: CierreManual) -> CierreDelPanel | None:
    match cierre:
        case SinCierre():
            return None
        case CierrePorJornada(jornada=jornada):
            return CierreDelPanel(tipo=TipoDeCierre.POR_HOY, jornada=jornada)
        case CierreHastaNuevoAviso():
            return CierreDelPanel(tipo=TipoDeCierre.HASTA_NUEVO_AVISO, jornada=None)
        case _:
            assert_never(cierre)


def cambio_pendiente_del_panel(jornada: Jornada) -> CambioPendiente | None:
    pendiente = jornada.cambio_pendiente
    if pendiente is None:
        return None
    reglas, desde = pendiente
    return CambioPendiente(
        zona_horaria=reglas.zona.nombre, hora_de_corte=reglas.corte, desde_jornada=desde
    )


def _disponible(
    local: Local, version: VersionDelLocal, ahora: datetime, url_de: UrlDeImagen
) -> PanelDisponible:
    datos = local.datos
    # Las reglas que rigen ahora: un cambio que ya empezó no se muestra como pendiente.
    jornada = local.jornada.consolidar(ahora)
    return PanelDisponible(
        version=version,
        slug=local.slug.valor,
        nombre=datos.nombre,
        descripcion=datos.descripcion,
        direccion=datos.direccion,
        whatsapp=datos.whatsapp.numero,
        color=datos.color.hexadecimal,
        modalidades=tuple(sorted(datos.modalidades)),
        zona_horaria=jornada.reglas_vigentes.zona.nombre,
        hora_de_corte=jornada.reglas_vigentes.corte,
        cambio_pendiente=cambio_pendiente_del_panel(jornada),
        franjas=local.horario.franjas,
        cierre_manual=cierre_del_panel(local.cierre_manual),
        logo_url=url_de_imagen(local, TipoDeImagen.LOGO, url_de),
        portada_url=url_de_imagen(local, TipoDeImagen.PORTADA, url_de),
        abierto_ahora=local.esta_abierto(ahora),
        proxima_apertura=local.proxima_apertura(ahora),
    )


def crear_vista_del_panel(
    local: Local, version: VersionDelLocal, ahora: datetime, url_de: UrlDeImagen
) -> VistaDelPanel:
    """La variante la decide el estado; el `match` es exhaustivo, como en la tienda."""
    match local.estado:
        case Activo():
            return _disponible(local, version, ahora, url_de)
        case Suspendido():
            return PanelSuspendido(
                version=version, slug=local.slug.valor, nombre=local.datos.nombre
            )
        case _:
            assert_never(local.estado)
```

## Paso 4: Correr los tests y ver que pasan

Run: `uv run pytest tests/integracion/test_punta_a_punta.py tests/unitarios/locales/test_casos_de_uso_del_panel.py tests/unitarios/locales/test_vista_del_panel.py -v && uv run ruff check && uv run ruff format --check && uv run mypy && uv run pytest`
Expected: PASS, ruff y mypy limpios, y la suite completa en `413 passed`

## Paso 5: Commit

```bash
git add src/minutas/composicion.py src/minutas/locales/aplicacion/actualizar_datos_del_local.py src/minutas/locales/aplicacion/cambiar_hora_de_corte.py src/minutas/locales/aplicacion/cerrar_manualmente.py src/minutas/locales/aplicacion/obtener_local_del_panel.py src/minutas/locales/aplicacion/panel_del_local.py src/minutas/locales/aplicacion/reabrir.py src/minutas/locales/aplicacion/reemplazar_horario.py src/minutas/locales/aplicacion/subir_imagen_del_local.py src/minutas/locales/aplicacion/tipo_de_cierre.py src/minutas/locales/aplicacion/vista_de_tienda.py src/minutas/locales/aplicacion/vista_del_panel.py tests/integracion/test_punta_a_punta.py tests/unitarios/locales/test_casos_de_uso_del_panel.py tests/unitarios/locales/test_vista_del_panel.py
git rm src/minutas/locales/aplicacion/modificar_local.py
git commit -m "feat(locales): vista del panel con versión y casos de uso del admin que la devuelven" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```
