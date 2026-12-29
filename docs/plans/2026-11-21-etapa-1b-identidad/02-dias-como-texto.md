# Tarea 2: El día de las franjas como código de texto

**Archivos:**
- Crear: `src/minutas/api/esquemas_comunes.py`
- Modificar: `src/minutas/api/esquemas_de_tienda.py`
- Test: `tests/api/test_tiendas.py`
- Test: `tests/unitarios/test_dias_http.py`

---

## Decisiones de diseño

**¿Por qué?**
- Es el segundo pendiente del diseño y la convención de cuerpos del spec general: un enumerado viaja como código de texto (`"lunes"`), nunca como número, porque el cliente tendría que conocer la numeración (en JavaScript `getDay()` empieza el domingo).

**¿Dónde vive la traducción?**
- En la API, en `api/esquemas_comunes.py`, porque la usan la tienda y el panel: `DiaHttp` es un `StrEnum` con los mismos nombres que `DiaDeLaSemana`, así que la ida y la vuelta van por nombre (`DiaHttp[dia.name]`), sin tabla ni `if`. Ahí también quedan `Hora` y `FranjaHttp`.
- El dominio sigue con la numeración de `date.weekday()`, que es la que usa para calcular. Un día numérico en un request es `422 solicitud_invalida`.

---

## Paso 1: Escribir el test que falla

`tests/api/test_tiendas.py` (cambios):

```diff
@@ -54,8 +54,8 @@ async def test_obtener_tienda_abierta_devuelve_los_datos_publicos(
         "modalidades": ["retiro"],
         "zona_horaria": "America/Argentina/Buenos_Aires",
         "horarios": [
-            {"dia": 4, "apertura": "19:00", "cierre": "01:00"},
-            {"dia": 5, "apertura": "19:00", "cierre": "01:00"},
+            {"dia": "viernes", "apertura": "19:00", "cierre": "01:00"},
+            {"dia": "sabado", "apertura": "19:00", "cierre": "01:00"},
         ],
         "logo_url": f"/api/v1/imagenes/{LOGO}",
         "portada_url": None,
```

`tests/unitarios/test_dias_http.py`:

```python
import pytest

from minutas.api.esquemas_comunes import DiaHttp
from minutas.locales.dominio.dia_de_la_semana import DiaDeLaSemana


@pytest.mark.parametrize("dia", list(DiaDeLaSemana))
def test_dia_http_ida_y_vuelta_cubre_todos_los_dias(dia: DiaDeLaSemana) -> None:
    assert DiaHttp.desde_dominio(dia).a_dominio() == dia


def test_dia_http_usa_codigos_de_texto() -> None:
    assert [dia.value for dia in DiaHttp] == [
        "lunes",
        "martes",
        "miercoles",
        "jueves",
        "viernes",
        "sabado",
        "domingo",
    ]
```

## Paso 2: Correr el test y ver que falla

Run: `uv run pytest tests/api/test_tiendas.py tests/unitarios/test_dias_http.py -v`
Expected: FAIL con `ModuleNotFoundError: No module named 'minutas.api.esquemas_comunes'`

## Paso 3: Implementación

`src/minutas/api/esquemas_comunes.py`:

```python
"""Valores que comparten la tienda y el panel: la hora del local y las franjas."""

from datetime import time
from enum import StrEnum
from typing import Annotated

from pydantic import BaseModel, PlainSerializer

from minutas.locales.dominio.dia_de_la_semana import DiaDeLaSemana
from minutas.locales.dominio.franja_horaria import FranjaHoraria

Hora = Annotated[time, PlainSerializer(lambda hora: hora.strftime("%H:%M"), return_type=str)]


class DiaHttp(StrEnum):
    """El día como código de texto: un número obligaría al cliente a conocer la numeración."""

    LUNES = "lunes"
    MARTES = "martes"
    MIERCOLES = "miercoles"
    JUEVES = "jueves"
    VIERNES = "viernes"
    SABADO = "sabado"
    DOMINGO = "domingo"

    @classmethod
    def desde_dominio(cls, dia: DiaDeLaSemana) -> "DiaHttp":
        return cls[dia.name]

    def a_dominio(self) -> DiaDeLaSemana:
        return DiaDeLaSemana[self.name]


class FranjaHttp(BaseModel):
    dia: DiaHttp
    apertura: Hora
    cierre: Hora

    @classmethod
    def desde_dominio(cls, franja: FranjaHoraria) -> "FranjaHttp":
        return cls(
            dia=DiaHttp.desde_dominio(franja.dia), apertura=franja.apertura, cierre=franja.cierre
        )
```

`src/minutas/api/esquemas_de_tienda.py` (cambios):

```diff
@@ -1,27 +1,19 @@
 """Esquemas HTTP de la tienda pública: traducen la vista de la aplicación, sin calcular nada."""
 
-from datetime import datetime, time
+from datetime import datetime
 from functools import singledispatch
-from typing import Annotated, Literal
+from typing import Literal
 
-from pydantic import BaseModel, PlainSerializer
+from pydantic import BaseModel
 
+from minutas.api.esquemas_comunes import FranjaHttp
 from minutas.locales.aplicacion.vista_de_tienda import (
     TiendaDisponible,
     TiendaNoDisponible,
     VistaDeTienda,
 )
-from minutas.locales.dominio.dia_de_la_semana import DiaDeLaSemana
 from minutas.locales.dominio.modalidad import Modalidad
 
-Hora = Annotated[time, PlainSerializer(lambda hora: hora.strftime("%H:%M"), return_type=str)]
-
-
-class FranjaHttp(BaseModel):
-    dia: DiaDeLaSemana
-    apertura: Hora
-    cierre: Hora
-
 
 class TiendaHttp(BaseModel):
     disponible: Literal[True] = True
@@ -62,10 +54,7 @@ def _(vista: TiendaDisponible) -> TiendaHttp:
         color=vista.color,
         modalidades=list(vista.modalidades),
         zona_horaria=vista.zona_horaria,
-        horarios=[
-            FranjaHttp(dia=franja.dia, apertura=franja.apertura, cierre=franja.cierre)
-            for franja in vista.franjas
-        ],
+        horarios=[FranjaHttp.desde_dominio(franja) for franja in vista.franjas],
         logo_url=vista.logo_url,
         portada_url=vista.portada_url,
         abierto_ahora=vista.abierto_ahora,
```

## Paso 4: Correr los tests y ver que pasan

Run: `uv run pytest tests/api/test_tiendas.py tests/unitarios/test_dias_http.py -v && uv run ruff check && uv run ruff format --check && uv run mypy && uv run pytest`
Expected: PASS, ruff y mypy limpios, y la suite completa en `317 passed`

## Paso 5: Commit

```bash
git add src/minutas/api/esquemas_comunes.py src/minutas/api/esquemas_de_tienda.py tests/api/test_tiendas.py tests/unitarios/test_dias_http.py
git commit -m "feat(api): el día de las franjas como código de texto" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```
