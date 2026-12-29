# Tarea 11: Versión esperada al leer el local

**Archivos:**
- Crear: `src/minutas/locales/aplicacion/version_del_local.py`
- Modificar: `src/minutas/locales/aplicacion/repositorio_de_locales.py`
- Modificar: `src/minutas/locales/infraestructura/repositorio_de_locales_sqlalchemy.py`
- Modificar: `tests/soporte/locales_en_memoria.py`
- Test: `tests/integracion/test_repositorio_de_locales.py`
- Test: `tests/unitarios/locales/test_version_del_local.py`

---

## Decisiones de diseño

**¿Qué es `VersionDelLocal`?** El objeto de valor de la aplicación de Locales con la versión que el panel tenía al editar (`ETag`/`If-Match`). La versión sigue fuera del agregado: la lleva el repositorio.

**`obtener(esperada)`:** si la fila tiene otra versión, `LocalModificadoEnParalelo` (409) sin cargar las franjas. El `UPDATE` sigue comparando contra la versión leída, así que también cubre una edición que se cruce después de la lectura.

**`version()`:** la leída o agregada; después de `guardar`, la nueva. La usan los casos de uso del panel para responder el `ETag` actualizado (tarea 12).

**La consola no manda versión:** el owner actúa sobre lo último que hay.

---

## Paso 1: Escribir el test que falla

`tests/integracion/test_repositorio_de_locales.py` (cambios):

```diff
@@ -6,6 +6,7 @@ from sqlalchemy import text
 from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
 
 from minutas.compartido.dominio.local_id import LocalId
+from minutas.locales.aplicacion.version_del_local import VersionDelLocal
 from minutas.locales.dominio.cierre_manual import CierrePorJornada
 from minutas.locales.dominio.dia_de_la_semana import DiaDeLaSemana
 from minutas.locales.dominio.errores import (
@@ -229,3 +230,30 @@ async def test_guardar_sin_cambiar_el_horario_no_reescribe_las_franjas(
 
     assert antes == despues
     assert len(antes) == 1
+
+
+async def test_obtener_con_la_version_esperada_y_exponer_la_nueva_al_guardar(
+    fabrica_de_sesiones: Fabrica,
+) -> None:
+    local = nuevo_local()
+    await agregar(fabrica_de_sesiones, local)
+
+    async with UnidadDelLocalSQLAlchemy(fabrica_de_sesiones, local.id) as unidad:
+        leido = await unidad.locales.obtener(VersionDelLocal(0))
+        assert unidad.locales.version() == VersionDelLocal(0)
+        leido.cerrar_hasta_nuevo_aviso()
+        await unidad.locales.guardar(leido)
+        assert unidad.locales.version() == VersionDelLocal(1)
+        await unidad.confirmar()
+
+
+async def test_obtener_con_una_version_vieja_falla_sin_cargar_el_local(
+    fabrica_de_sesiones: Fabrica,
+) -> None:
+    local = nuevo_local()
+    await agregar(fabrica_de_sesiones, local)
+    await modificar(fabrica_de_sesiones, local.id, Local.cerrar_hasta_nuevo_aviso)
+
+    async with UnidadDelLocalSQLAlchemy(fabrica_de_sesiones, local.id) as unidad:
+        with pytest.raises(LocalModificadoEnParalelo):
+            await unidad.locales.obtener(VersionDelLocal(0))
```

`tests/soporte/locales_en_memoria.py` (cambios):

```diff
@@ -5,6 +5,7 @@ from types import TracebackType
 from typing import Self
 
 from minutas.compartido.dominio.local_id import LocalId
+from minutas.locales.aplicacion.version_del_local import VersionDelLocal
 from minutas.locales.dominio.errores import LocalModificadoEnParalelo, LocalNoEncontrado, SlugEnUso
 from minutas.locales.dominio.local import Local
 from minutas.locales.dominio.slug import Slug
@@ -46,13 +47,20 @@ class RepositorioDeLocalesEnMemoria:
         self.pendiente: Local | None = None
         self.version_leida: int | None = None
 
-    async def obtener(self) -> Local:
+    async def obtener(self, esperada: VersionDelLocal | None = None) -> Local:
         guardado = self._base.locales.get(self._local_id)
         if guardado is None:
             raise LocalNoEncontrado("El local no existe")
+        if esperada is not None and self._base.versiones[self._local_id] != esperada.valor:
+            raise LocalModificadoEnParalelo("El local cambió mientras lo editabas")
         self.version_leida = self._base.versiones[self._local_id]
         return deepcopy(guardado)
 
+    def version(self) -> VersionDelLocal:
+        if self.version_leida is None:
+            raise RuntimeError("Antes de pedir la versión hay que obtener o agregar el local")
+        return VersionDelLocal(self.version_leida)
+
     async def agregar(self, local: Local) -> None:
         assert local.id == self._local_id, "RLS: solo se inserta el local fijado"
         self._asegurar_slug_libre(local)
```

`tests/unitarios/locales/test_version_del_local.py`:

```python
import pytest

from minutas.locales.aplicacion.version_del_local import VersionDelLocal


def test_version_del_local_se_muestra_como_su_numero() -> None:
    assert str(VersionDelLocal(3)) == "3"


def test_version_del_local_negativa_falla() -> None:
    with pytest.raises(ValueError, match="negativa"):
        VersionDelLocal(-1)
```

## Paso 2: Correr el test y ver que falla

Run: `uv run pytest tests/integracion/test_repositorio_de_locales.py tests/unitarios/locales/test_version_del_local.py -v`
Expected: FAIL con `ModuleNotFoundError: No module named 'minutas.locales.aplicacion.version_del_local'`

## Paso 3: Implementación

`src/minutas/locales/aplicacion/repositorio_de_locales.py` (cambios):

```diff
@@ -2,17 +2,24 @@
 
 from typing import Protocol
 
+from minutas.locales.aplicacion.version_del_local import VersionDelLocal
 from minutas.locales.dominio.local import Local
 
 
 class RepositorioDeLocales(Protocol):
-    async def obtener(self) -> Local:
+    async def obtener(self, esperada: VersionDelLocal | None = None) -> Local:
         """El local fijado, con sus franjas. Lanza `LocalNoEncontrado`.
 
-        Recuerda la versión leída: el bloqueo optimista compara contra ella al guardar.
+        Recuerda la versión leída: el bloqueo optimista compara contra ella al guardar. Con
+        una versión esperada distinta de la guardada, lanza `LocalModificadoEnParalelo` sin
+        cargar las franjas (el panel editaba un local viejo).
         """
         ...
 
+    def version(self) -> VersionDelLocal:
+        """La versión leída o agregada; después de `guardar`, la nueva."""
+        ...
+
     async def agregar(self, local: Local) -> None:
         """Lanza `SlugEnUso` si otro local ya tiene ese slug."""
         ...
```

`src/minutas/locales/aplicacion/version_del_local.py`:

```python
"""La versión del local que el panel tenía al editar (`ETag` / `If-Match`).

No es parte del agregado: la lleva el repositorio, que la compara al leer y al guardar.
"""

from dataclasses import dataclass


@dataclass(frozen=True, slots=True, order=True)
class VersionDelLocal:
    valor: int

    def __post_init__(self) -> None:
        if self.valor < 0:
            raise ValueError(f"Una versión no puede ser negativa: {self.valor}")

    def __str__(self) -> str:
        return str(self.valor)
```

`src/minutas/locales/infraestructura/repositorio_de_locales_sqlalchemy.py` (cambios):

```diff
@@ -11,6 +11,7 @@ from sqlalchemy.ext.asyncio import AsyncSession
 from minutas.compartido.dominio.identificador import Identificador
 from minutas.compartido.dominio.local_id import LocalId
 from minutas.compartido.infraestructura.errores_de_base import viola_restriccion
+from minutas.locales.aplicacion.version_del_local import VersionDelLocal
 from minutas.locales.dominio.cierre_manual import (
     CierreHastaNuevoAviso,
     CierreManual,
@@ -66,7 +67,7 @@ class RepositorioDeLocalesSQLAlchemy:
         self._horario_leido: Horario | None = None
         self._version_leida: int | None = None
 
-    async def obtener(self) -> Local:
+    async def obtener(self, esperada: VersionDelLocal | None = None) -> Local:
         fila = (
             (
                 await self._sesion.execute(
@@ -78,6 +79,8 @@ class RepositorioDeLocalesSQLAlchemy:
         )
         if fila is None:
             raise LocalNoEncontrado("El local no existe")
+        if esperada is not None and fila["version"] != esperada.valor:
+            raise LocalModificadoEnParalelo(MENSAJE_DE_CONFLICTO)
         franjas = (
             await self._sesion.execute(
                 select(FRANJAS_HORARIAS)
@@ -112,6 +115,9 @@ class RepositorioDeLocalesSQLAlchemy:
         if local.horario != self._horario_leido:
             await self._reemplazar_franjas(local)
 
+    def version(self) -> VersionDelLocal:
+        return VersionDelLocal(self._version_a_comparar())
+
     def _version_a_comparar(self) -> int:
         if self._version_leida is None:
             raise RuntimeError("Antes de guardar el local hay que obtenerlo o agregarlo")
```

## Paso 4: Correr los tests y ver que pasan

Run: `uv run pytest tests/integracion/test_repositorio_de_locales.py tests/unitarios/locales/test_version_del_local.py -v && uv run ruff check && uv run ruff format --check && uv run mypy && uv run pytest`
Expected: PASS, ruff y mypy limpios, y la suite completa en `409 passed`

## Paso 5: Commit

```bash
git add src/minutas/locales/aplicacion/repositorio_de_locales.py src/minutas/locales/aplicacion/version_del_local.py src/minutas/locales/infraestructura/repositorio_de_locales_sqlalchemy.py tests/integracion/test_repositorio_de_locales.py tests/soporte/locales_en_memoria.py tests/unitarios/locales/test_version_del_local.py
git commit -m "feat(locales): versión esperada al leer el local y versión nueva al guardarlo" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```
