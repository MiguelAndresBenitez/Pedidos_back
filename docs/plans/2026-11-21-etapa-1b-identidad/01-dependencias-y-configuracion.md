# Tarea 1: Dependencias, configuración y composición sin la capa HTTP

**Archivos:**
- Modificar: `pyproject.toml`
- Modificar: `src/minutas/api/rutas_de_imagenes.py`
- Modificar: `src/minutas/compartido/infraestructura/configuracion.py`
- Modificar: `src/minutas/composicion.py`
- Modificar: `uv.lock`
- Modificar: `tests/api/conftest.py`
- Borrar: `src/minutas/api/rutas_publicas.py`
- Test: `tests/api/test_imagenes.py`
- Test: `tests/integracion/test_punta_a_punta.py`
- Test: `tests/unitarios/compartido/test_configuracion.py`

---

## Decisiones de diseño

**¿Por qué `composicion.py` deja de importar `minutas.api.rutas_publicas`?**
- Es el primer pendiente del diseño: la raíz de composición dependía de la capa HTTP justo antes de que la 1b sume routers. La URL de las imágenes pasa a la configuración (`MINUTAS_URL_DE_IMAGENES`, por defecto `/api/v1/imagenes`) y la ruta declara su propio prefijo, `PREFIJO_DE_IMAGENES`. Un test fija que los dos coinciden por defecto.
- El diseño pide que la API devuelva siempre la URL completa: en producción la configuración exige una URL `https://` (`https://morfeed.app/api/v1/imagenes`) y no arranca con una ruta relativa.

**Configuración nueva:**
- `MINUTAS_GOOGLE_CLIENT_ID` y `MINUTAS_ORIGENES_PERMITIDOS` son obligatorias: sin ellas ningún login funciona o toda escritura responde 403, así que mejor no arrancar.
- Los orígenes llegan separados por comas (`NoDecode` evita que pydantic-settings los lea como JSON) y se validan al arrancar: esquema, host y puerto, sin ruta, sin barra final y en minúsculas. Un origen mal escrito rechazaría todo en silencio.
- Los plazos de la sesión son duraciones ISO 8601 (`P7D`, `P30D`); la configuración también valida que sean coherentes, para fallar al arrancar (la regla vive en `PoliticaDeSesiones`, tarea 5).

**Dependencias nuevas:** `google-auth` (verificación del ID token), `httpx` (certificados de Google; pasa de desarrollo a la app), `python-multipart` (la subida por stream) y, para los tests, `cryptography` (firma tokens con claves propias, sin red).

---

## Paso 1: Escribir el test que falla

`tests/api/conftest.py` (cambios):

```diff
@@ -11,6 +11,7 @@ from minutas.compartido.infraestructura.configuracion import Configuracion
 from soporte.servicios_en_memoria import ServiciosEnMemoria
 
 URL_APP = "postgresql+asyncpg://minutas_app:clave@localhost:5432/minutas"
+ORIGEN = "https://morfeed.app"
 
 
 @pytest.fixture
@@ -19,6 +20,8 @@ def configuracion(tmp_path: Path) -> Configuracion:
         url_base_de_datos=SecretStr(URL_APP),
         entorno="pruebas",
         directorio_de_imagenes=tmp_path / "imagenes",
+        google_client_id="minutas.apps.googleusercontent.com",
+        origenes_permitidos=frozenset({ORIGEN}),
     )
```

`tests/api/test_imagenes.py` (cambios):

```diff
@@ -6,6 +6,7 @@ import httpx
 import pytest
 
 from minutas.api.app import crear_app
+from minutas.api.rutas_de_imagenes import PREFIJO_DE_IMAGENES
 from minutas.compartido.infraestructura.configuracion import Configuracion
 from minutas.locales.infraestructura.almacen_de_imagenes_en_disco import AlmacenDeImagenesEnDisco
 from soporte.servicios_en_memoria import ServiciosEnMemoria
@@ -54,3 +55,8 @@ async def test_obtener_imagen_con_barras_codificadas_no_llega_a_la_ruta(
     # El %2F se decodifica antes de rutear: queda un path de varios segmentos que ninguna ruta
     # acepta, así que responde el 404 genérico y no el de la imagen.
     assert respuesta.json()["code"] == "ruta_inexistente"
+
+
+def test_la_url_de_imagenes_por_defecto_es_la_de_la_ruta(configuracion: Configuracion) -> None:
+    """El almacén arma las URLs con la configuración; la ruta las sirve con su prefijo."""
+    assert configuracion.url_de_imagenes == PREFIJO_DE_IMAGENES
```

`tests/integracion/test_punta_a_punta.py` (cambios):

```diff
@@ -23,6 +23,8 @@ from soporte.reloj_fijo import RelojFijo
 
 pytestmark = pytest.mark.integracion
 
+ORIGEN = "https://morfeed.app"
+
 
 def horario_de_todo_el_dia() -> Horario:
     """Abierto toda la semana: cada franja va de un corte (06:00) hasta un minuto antes del otro."""
@@ -40,6 +42,8 @@ def configuracion(base_migrada: BaseDePrueba, tmp_path: Path) -> Configuracion:
     return Configuracion(
         url_base_de_datos=SecretStr(base_migrada.url_app()),
         directorio_de_imagenes=tmp_path / "imagenes",
+        google_client_id="minutas.apps.googleusercontent.com",
+        origenes_permitidos=frozenset({ORIGEN}),
     )
```

`tests/unitarios/compartido/test_configuracion.py` (cambios):

```diff
@@ -1,3 +1,4 @@
+from datetime import timedelta
 from pathlib import Path
 
 import pytest
@@ -16,6 +17,11 @@ VARIABLES = (
     "NIVEL_DE_REGISTRO",
     "ENTORNO",
     "DIRECTORIO_DE_IMAGENES",
+    "URL_DE_IMAGENES",
+    "GOOGLE_CLIENT_ID",
+    "ORIGENES_PERMITIDOS",
+    "SESION_INACTIVIDAD_MAXIMA",
+    "SESION_DURACION_MAXIMA",
 )
 
 
@@ -25,37 +31,61 @@ def entorno_vacio(monkeypatch: pytest.MonkeyPatch) -> None:
         monkeypatch.delenv(f"MINUTAS_{variable}", raising=False)
 
 
-def test_configuracion_lee_variables_con_prefijo_minutas(monkeypatch: pytest.MonkeyPatch) -> None:
+@pytest.fixture
+def entorno_minimo(monkeypatch: pytest.MonkeyPatch) -> None:
     monkeypatch.setenv("MINUTAS_URL_BASE_DE_DATOS", URL_APP)
+    monkeypatch.setenv("MINUTAS_GOOGLE_CLIENT_ID", "minutas.apps.googleusercontent.com")
+    monkeypatch.setenv("MINUTAS_ORIGENES_PERMITIDOS", "https://morfeed.app")
 
+
+@pytest.mark.usefixtures("entorno_minimo")
+def test_configuracion_lee_variables_con_prefijo_minutas() -> None:
     configuracion = Configuracion()
 
     assert configuracion.url_base_de_datos.get_secret_value() == URL_APP
     assert configuracion.nivel_de_registro == "INFO"
     assert configuracion.entorno == "desarrollo"
     assert configuracion.directorio_de_imagenes == Path("/var/lib/minutas/imagenes")
+    assert configuracion.url_de_imagenes == "/api/v1/imagenes"
+    assert configuracion.sesion_inactividad_maxima == timedelta(days=7)
+    assert configuracion.sesion_duracion_maxima == timedelta(days=30)
 
 
-def test_configuracion_oculta_la_url_al_mostrarse(monkeypatch: pytest.MonkeyPatch) -> None:
-    monkeypatch.setenv("MINUTAS_URL_BASE_DE_DATOS", URL_APP)
+@pytest.mark.usefixtures("entorno_minimo")
+def test_configuracion_separa_los_origenes_permitidos(monkeypatch: pytest.MonkeyPatch) -> None:
+    monkeypatch.setenv("MINUTAS_ORIGENES_PERMITIDOS", "https://morfeed.app, http://localhost:5173")
+
+    assert Configuracion().origenes_permitidos == {"https://morfeed.app", "http://localhost:5173"}
+
+
+@pytest.mark.usefixtures("entorno_minimo")
+def test_configuracion_lee_la_duracion_de_la_sesion_en_iso_8601(
+    monkeypatch: pytest.MonkeyPatch,
+) -> None:
+    monkeypatch.setenv("MINUTAS_SESION_INACTIVIDAD_MAXIMA", "PT1H")
+
+    assert Configuracion().sesion_inactividad_maxima == timedelta(hours=1)
+
 
+@pytest.mark.usefixtures("entorno_minimo")
+def test_configuracion_oculta_la_url_al_mostrarse() -> None:
     configuracion = Configuracion()
 
     assert "clave" not in repr(configuracion)
     assert "clave" not in str(configuracion.model_dump())
 
 
+@pytest.mark.usefixtures("entorno_minimo")
 def test_configuracion_ignora_la_url_del_owner(monkeypatch: pytest.MonkeyPatch) -> None:
-    monkeypatch.setenv("MINUTAS_URL_BASE_DE_DATOS", URL_APP)
     monkeypatch.setenv("MINUTAS_URL_BASE_DE_DATOS_MIGRACIONES", URL_OWNER)
 
     assert "url_base_de_datos_migraciones" not in Configuracion().model_dump()
 
 
+@pytest.mark.usefixtures("entorno_minimo")
 def test_configuracion_con_nivel_de_registro_desconocido_falla(
     monkeypatch: pytest.MonkeyPatch,
 ) -> None:
-    monkeypatch.setenv("MINUTAS_URL_BASE_DE_DATOS", URL_APP)
     monkeypatch.setenv("MINUTAS_NIVEL_DE_REGISTRO", "CHARLATAN")
 
     with pytest.raises(ValidationError, match="nivel_de_registro"):
@@ -67,6 +97,13 @@ def test_configuracion_sin_url_de_base_de_datos_falla() -> None:
         Configuracion()
 
 
+def test_configuracion_sin_client_id_ni_origenes_falla(monkeypatch: pytest.MonkeyPatch) -> None:
+    monkeypatch.setenv("MINUTAS_URL_BASE_DE_DATOS", URL_APP)
+
+    with pytest.raises(ValidationError, match=r"(?s)google_client_id.*origenes_permitidos"):
+        Configuracion()
+
+
 def test_configuracion_de_migraciones_lee_solo_la_url_del_owner(
     monkeypatch: pytest.MonkeyPatch,
 ) -> None:
@@ -76,3 +113,40 @@ def test_configuracion_de_migraciones_lee_solo_la_url_del_owner(
 
     assert list(configuracion.model_dump()) == ["url_base_de_datos_migraciones"]
     assert configuracion.url_base_de_datos_migraciones.get_secret_value() == URL_OWNER
+
+
+@pytest.mark.usefixtures("entorno_minimo")
+@pytest.mark.parametrize(
+    "origenes",
+    ["https://morfeed.app/", "https://Morfeed.app", "morfeed.app", "https://a.app/panel", ","],
+)
+def test_configuracion_con_un_origen_mal_escrito_falla(
+    monkeypatch: pytest.MonkeyPatch, origenes: str
+) -> None:
+    monkeypatch.setenv("MINUTAS_ORIGENES_PERMITIDOS", origenes)
+
+    with pytest.raises(ValidationError, match="orígenes inválidos"):
+        Configuracion()
+
+
+@pytest.mark.usefixtures("entorno_minimo")
+def test_configuracion_con_inactividad_mayor_que_la_duracion_falla(
+    monkeypatch: pytest.MonkeyPatch,
+) -> None:
+    monkeypatch.setenv("MINUTAS_SESION_INACTIVIDAD_MAXIMA", "P31D")
+
+    with pytest.raises(ValidationError, match="inactividad máxima"):
+        Configuracion()
+
+
+@pytest.mark.usefixtures("entorno_minimo")
+def test_configuracion_de_produccion_exige_la_url_completa_de_las_imagenes(
+    monkeypatch: pytest.MonkeyPatch,
+) -> None:
+    monkeypatch.setenv("MINUTAS_ENTORNO", "produccion")
+
+    with pytest.raises(ValidationError, match="url_de_imagenes"):
+        Configuracion()
+
+    monkeypatch.setenv("MINUTAS_URL_DE_IMAGENES", "https://morfeed.app/api/v1/imagenes")
+    assert Configuracion().url_de_imagenes == "https://morfeed.app/api/v1/imagenes"
```

## Paso 2: Correr el test y ver que falla

Run: `uv run pytest tests/api/test_imagenes.py tests/integracion/test_punta_a_punta.py tests/unitarios/compartido/test_configuracion.py -v`
Expected: FAIL con `ImportError: cannot import name 'PREFIJO_DE_IMAGENES' from 'minutas.api.rutas_de_imagenes'`

## Paso 3: Implementación

```bash
uv add google-auth httpx python-multipart
uv add --dev cryptography
```

Eso actualiza `pyproject.toml` y `uv.lock`.

`src/minutas/api/rutas_de_imagenes.py` (cambios):

```diff
@@ -4,11 +4,12 @@ from fastapi import APIRouter
 from fastapi.responses import FileResponse
 
 from minutas.api.dependencias import LectorInyectado
-from minutas.api.rutas_publicas import RUTA_DE_IMAGENES
 from minutas.locales.dominio.errores import ImagenInvalida, ImagenNoEncontrada
 from minutas.locales.dominio.imagen import NombreDeImagen
 
-router_de_imagenes = APIRouter(prefix=RUTA_DE_IMAGENES, tags=["imagenes"])
+PREFIJO_DE_IMAGENES = "/api/v1/imagenes"
+
+router_de_imagenes = APIRouter(prefix=PREFIJO_DE_IMAGENES, tags=["imagenes"])
 
 CACHE_DE_IMAGENES = "public, max-age=31536000, immutable"
```

`src/minutas/api/rutas_publicas.py`: borrarlo (`git rm src/minutas/api/rutas_publicas.py`).

`src/minutas/compartido/infraestructura/configuracion.py` (cambios):

```diff
@@ -1,13 +1,17 @@
 """Configuración leída de variables de entorno MINUTAS_*, una clase por proceso."""
 
+import re
+from datetime import timedelta
 from pathlib import Path
-from typing import Literal
+from typing import Annotated, Literal, Self
 
-from pydantic import SecretStr
-from pydantic_settings import BaseSettings, SettingsConfigDict
+from pydantic import SecretStr, field_validator, model_validator
+from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict
 
 NivelDeRegistro = Literal["DEBUG", "INFO", "WARNING", "ERROR"]
 Entorno = Literal["desarrollo", "pruebas", "produccion"]
+# Un origen es esquema, host y puerto opcional, como lo manda el navegador: sin ruta ni barra.
+PATRON_DE_ORIGEN = re.compile(r"https?://[a-z0-9.-]+(:[0-9]+)?")
 
 
 class Configuracion(BaseSettings):
@@ -19,6 +23,42 @@ class Configuracion(BaseSettings):
     nivel_de_registro: NivelDeRegistro = "INFO"
     entorno: Entorno = "desarrollo"
     directorio_de_imagenes: Path = Path("/var/lib/minutas/imagenes")
+    # Dónde se publican las imágenes; en producción, la URL completa (`https://morfeed.app/...`).
+    url_de_imagenes: str = "/api/v1/imagenes"
+    google_client_id: str
+    origenes_permitidos: Annotated[frozenset[str], NoDecode]
+    sesion_inactividad_maxima: timedelta = timedelta(days=7)
+    sesion_duracion_maxima: timedelta = timedelta(days=30)
+
+    @field_validator("origenes_permitidos", mode="before")
+    @classmethod
+    def separar_origenes(cls, valor: object) -> object:
+        """`https://morfeed.app,http://localhost:5173` llega como un texto separado por comas."""
+        if isinstance(valor, str):
+            return frozenset(origen.strip() for origen in valor.split(",") if origen.strip())
+        return valor
+
+    @field_validator("origenes_permitidos")
+    @classmethod
+    def validar_origenes(cls, origenes: frozenset[str]) -> frozenset[str]:
+        """Un origen mal escrito haría responder 403 a toda escritura: mejor no arrancar."""
+        invalidos = sorted(origen for origen in origenes if not PATRON_DE_ORIGEN.fullmatch(origen))
+        if invalidos or not origenes:
+            raise ValueError(f"orígenes inválidos: {invalidos or 'ninguno'}")
+        return origenes
+
+    @model_validator(mode="after")
+    def validar_sesion(self) -> Self:
+        if not timedelta(0) < self.sesion_inactividad_maxima <= self.sesion_duracion_maxima:
+            raise ValueError("la inactividad máxima tiene que ser positiva y no pasar la duración")
+        return self
+
+    @model_validator(mode="after")
+    def validar_url_de_imagenes(self) -> Self:
+        """En producción la API devuelve la URL completa de las imágenes, nunca una ruta."""
+        if self.entorno == "produccion" and not self.url_de_imagenes.startswith("https://"):
+            raise ValueError("en producción url_de_imagenes tiene que ser una URL https completa")
+        return self
 
 
 class ConfiguracionDeMigraciones(BaseSettings):
```

`src/minutas/composicion.py` (cambios):

```diff
@@ -3,7 +3,6 @@
 from collections.abc import Awaitable, Callable
 from dataclasses import dataclass
 
-from minutas.api.rutas_publicas import RUTA_DE_IMAGENES
 from minutas.compartido.aplicacion.reloj import Reloj
 from minutas.compartido.dominio.local_id import LocalId
 from minutas.compartido.infraestructura.base_de_datos import (
@@ -68,7 +67,9 @@ def crear_servicios(configuracion: Configuracion) -> Servicios:
     def crear_unidad_del_directorio() -> UnidadDeTrabajoDelDirectorio:
         return UnidadDelDirectorioSQLAlchemy(fabrica)
 
-    imagenes = AlmacenDeImagenesEnDisco(configuracion.directorio_de_imagenes, RUTA_DE_IMAGENES)
+    imagenes = AlmacenDeImagenesEnDisco(
+        configuracion.directorio_de_imagenes, configuracion.url_de_imagenes
+    )
     return Servicios(
         crear_unidad_del_local=crear_unidad_del_local,
         crear_unidad_del_directorio=crear_unidad_del_directorio,
```

## Paso 4: Correr los tests y ver que pasan

Run: `uv run pytest tests/api/test_imagenes.py tests/integracion/test_punta_a_punta.py tests/unitarios/compartido/test_configuracion.py -v && uv run ruff check && uv run ruff format --check && uv run mypy && uv run pytest`
Expected: PASS, ruff y mypy limpios, y la suite completa en `309 passed`

## Paso 5: Commit

```bash
git add pyproject.toml src/minutas/api/rutas_de_imagenes.py src/minutas/compartido/infraestructura/configuracion.py src/minutas/composicion.py uv.lock tests/api/conftest.py tests/api/test_imagenes.py tests/integracion/test_punta_a_punta.py tests/unitarios/compartido/test_configuracion.py
git rm src/minutas/api/rutas_publicas.py
git commit -m "feat(compartido): configuración de google, orígenes, sesión y url de imágenes" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```
