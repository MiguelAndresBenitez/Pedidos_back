# Tarea 18: Consola: alta de admin, revocar y purgar sesiones

**Archivos:**
- Modificar: `src/minutas/cli/__main__.py`
- Modificar: `src/minutas/cli/comandos.py`
- Test: `tests/unitarios/cli/test_comandos_de_identidad.py`

---

## Decisiones de diseño

**Comandos:**
- `alta-admin --slug --email`: invita al email como admin; uno ya pendiente sale con 1 (`admin_ya_invitado`).
- `revocar-sesiones --email | --usuario-id` (uno de los dos, obligatorio): si el email está repetido entre vinculados, sale con 1 y pide el id.
- `purgar-sesiones`: borra las vencidas; se programa con cron en el servidor.

**Logs:** como en la 1a, el comando y el slug (`null` en los comandos sin local), nunca el email ni el mensaje de error, que puede repetirlo. Para dejar rastro sin datos personales, `alta-admin` registra el `usuario_id` invitado y `revocar-sesiones` el `usuario_id` y cuántas sesiones cerró. Un test fija que el email no llega al log.

---

## Paso 1: Escribir el test que falla

`tests/unitarios/cli/test_comandos_de_identidad.py`:

```python
from datetime import timedelta

import pytest
from structlog.testing import capture_logs

from minutas.cli.__main__ import correr
from minutas.identidad.dominio.email import Email
from minutas.identidad.dominio.sesion import Sesion
from minutas.identidad.dominio.token import Token
from minutas.identidad.dominio.usuario import UsuarioVinculado
from minutas.identidad.dominio.usuario_id import UsuarioId
from soporte.servicios_en_memoria import POLITICA_DE_PRUEBA, ServiciosEnMemoria

ALTA_LOCAL = ["alta-local", "--slug", "la-esquina", "--nombre", "X", "--whatsapp", "5493515123456"]
ALTA_ADMIN = ["alta-admin", "--slug", "la-esquina", "--email", " Ana@Ejemplo.com "]
ANA = Email("ana@ejemplo.com")


def vincular(memoria: ServiciosEnMemoria, sub: str) -> UsuarioId:
    usuario = UsuarioVinculado(id=UsuarioId.generar(), email=ANA, sub=sub)
    memoria.identidad.estado.usuarios[usuario.id] = usuario
    sesion = Sesion.iniciar(usuario.id, Token(sub), memoria.reloj.ahora(), POLITICA_DE_PRUEBA)
    memoria.identidad.estado.sesiones[sesion.id] = sesion
    return usuario.id


async def test_alta_admin_invita_el_email_normalizado(
    memoria: ServiciosEnMemoria, capsys: pytest.CaptureFixture[str]
) -> None:
    await correr(ALTA_LOCAL, memoria.servicios)

    assert await correr(ALTA_ADMIN, memoria.servicios) == 0

    [usuario] = memoria.identidad.estado.usuarios.values()
    assert usuario.email == ANA
    assert "Admin invitado en 'la-esquina'" in capsys.readouterr().out


async def test_alta_admin_repetida_sale_con_1(
    memoria: ServiciosEnMemoria, capsys: pytest.CaptureFixture[str]
) -> None:
    await correr(ALTA_LOCAL, memoria.servicios)
    await correr(ALTA_ADMIN, memoria.servicios)

    assert await correr(ALTA_ADMIN, memoria.servicios) == 1
    assert "invitación pendiente" in capsys.readouterr().err


async def test_alta_admin_de_un_local_inexistente_sale_con_1(memoria: ServiciosEnMemoria) -> None:
    assert await correr(ALTA_ADMIN, memoria.servicios) == 1
    assert memoria.identidad.estado.usuarios == {}


async def test_revocar_sesiones_por_email_y_por_id(
    memoria: ServiciosEnMemoria, capsys: pytest.CaptureFixture[str]
) -> None:
    vincular(memoria, "sub-1")
    assert await correr(["revocar-sesiones", "--email", "ana@ejemplo.com"], memoria.servicios) == 0
    assert "Sesiones cerradas: 1" in capsys.readouterr().out

    otra = vincular(memoria, "sub-2")
    vincular(memoria, "sub-3")
    assert await correr(["revocar-sesiones", "--email", "ana@ejemplo.com"], memoria.servicios) == 1
    assert "indicá el id" in capsys.readouterr().err
    argv = ["revocar-sesiones", "--usuario-id", str(otra)]
    assert await correr(argv, memoria.servicios) == 0


async def test_revocar_sesiones_sin_email_ni_id_es_un_error_de_uso(
    memoria: ServiciosEnMemoria,
) -> None:
    with pytest.raises(SystemExit) as salida:
        await correr(["revocar-sesiones"], memoria.servicios)

    assert salida.value.code == 2


async def test_purgar_sesiones_borra_las_vencidas(
    memoria: ServiciosEnMemoria, capsys: pytest.CaptureFixture[str]
) -> None:
    vincular(memoria, "sub-1")
    memoria.reloj.avanzar(timedelta(days=8))

    assert await correr(["purgar-sesiones"], memoria.servicios) == 0
    assert "Sesiones vencidas borradas: 1" in capsys.readouterr().out


async def test_el_email_no_llega_al_log_de_la_consola(memoria: ServiciosEnMemoria) -> None:
    await correr(ALTA_LOCAL, memoria.servicios)
    with capture_logs() as eventos:
        await correr(ALTA_ADMIN, memoria.servicios)
        await correr(["revocar-sesiones", "--email", "nadie@ejemplo.com"], memoria.servicios)

    assert eventos
    assert "ejemplo.com" not in str(eventos).lower()


async def test_la_consola_registra_el_id_del_usuario_y_cuantas_sesiones_cerro(
    memoria: ServiciosEnMemoria,
) -> None:
    usuario_id = vincular(memoria, "sub-1")
    with capture_logs() as eventos:
        await correr(["revocar-sesiones", "--email", "ana@ejemplo.com"], memoria.servicios)

    [revocadas] = [e for e in eventos if e["event"] == "sesiones_revocadas"]
    assert revocadas["usuario_id"] == str(usuario_id)
    assert revocadas["cantidad"] == 1
```

## Paso 2: Correr el test y ver que falla

Run: `uv run pytest tests/unitarios/cli/test_comandos_de_identidad.py -v`
Expected: FAIL con `SystemExit: 2` (argparse: `invalid choice: 'alta-admin'`)

## Paso 3: Implementación

`src/minutas/cli/__main__.py` (cambios):

```diff
@@ -46,15 +46,30 @@ def crear_parser() -> argparse.ArgumentParser:
     reactivar = subcomandos.add_parser("reactivar-local", help="Reactiva un local suspendido")
     reactivar.add_argument("--slug", required=True)
     reactivar.set_defaults(ejecutar=comandos.reactivar_local)
+
+    alta_admin = subcomandos.add_parser("alta-admin", help="Invita a un email como admin")
+    alta_admin.add_argument("--slug", required=True)
+    alta_admin.add_argument("--email", required=True)
+    alta_admin.set_defaults(ejecutar=comandos.alta_admin)
+
+    revocar = subcomandos.add_parser("revocar-sesiones", help="Cierra las sesiones de un usuario")
+    quien = revocar.add_mutually_exclusive_group(required=True)
+    quien.add_argument("--email")
+    quien.add_argument("--usuario-id", help="Si varios usuarios comparten el email")
+    revocar.set_defaults(ejecutar=comandos.revocar_sesiones)
+
+    purgar = subcomandos.add_parser("purgar-sesiones", help="Borra las sesiones vencidas (cron)")
+    purgar.set_defaults(ejecutar=comandos.purgar_sesiones)
     return parser
 
 
 async def correr(argv: Sequence[str], servicios: Servicios) -> int:
     """Ejecuta un comando y devuelve el código de salida: 0 si funcionó, 1 si no."""
     argumentos = crear_parser().parse_args(argv)
-    # Solo el comando y el slug: los argumentos pueden traer datos personales (el WhatsApp).
-    # Por la misma razón el mensaje de error no se registra: puede repetir el WhatsApp escrito.
-    registro = structlog.get_logger().bind(comando=argumentos.comando, slug=argumentos.slug)
+    # Solo el comando y el slug: los argumentos pueden traer datos personales (WhatsApp, email).
+    # Por la misma razón el mensaje de error no se registra: puede repetirlos.
+    slug = getattr(argumentos, "slug", None)
+    registro = structlog.get_logger().bind(comando=argumentos.comando, slug=slug)
     casos = crear_casos_de_uso(servicios)
     try:
         mensaje = await argumentos.ejecutar(argumentos, casos, servicios.reloj.ahora())
```

`src/minutas/cli/comandos.py` (cambios):

```diff
@@ -3,7 +3,11 @@
 import argparse
 from datetime import datetime
 
+import structlog
+
 from minutas.composicion import CasosDeUso
+from minutas.identidad.dominio.email import Email
+from minutas.identidad.dominio.usuario_id import UsuarioId
 from minutas.locales.dominio.modalidad import Modalidad
 from minutas.locales.dominio.slug import Slug
 from minutas.locales.dominio.whatsapp import Whatsapp
@@ -55,3 +59,35 @@ async def reactivar_local(
 ) -> str:
     await casos.reactivar_local.ejecutar(Slug(argumentos.slug))
     return f"Local '{argumentos.slug}' reactivado"
+
+
+async def alta_admin(argumentos: argparse.Namespace, casos: CasosDeUso, _ahora: datetime) -> str:
+    membresia = await casos.dar_de_alta_admin.ejecutar(
+        argumentos.slug, Email.desde_texto(argumentos.email)
+    )
+    # El id del usuario (no es un dato personal) deja rastro de a quién se invitó.
+    structlog.get_logger().info("admin_invitado", usuario_id=str(membresia.usuario_id))
+    return f"Admin invitado en '{argumentos.slug}': ya puede entrar con Google"
+
+
+async def revocar_sesiones(
+    argumentos: argparse.Namespace, casos: CasosDeUso, _ahora: datetime
+) -> str:
+    """Por email; si varios usuarios vinculados lo comparten, con `--usuario-id`."""
+    revocar = casos.revocar_sesiones
+    revocadas = await (
+        revocar.ejecutar_por_id(UsuarioId.desde_texto(argumentos.usuario_id))
+        if argumentos.usuario_id
+        else revocar.ejecutar_por_email(Email.desde_texto(argumentos.email))
+    )
+    structlog.get_logger().info(
+        "sesiones_revocadas", usuario_id=str(revocadas.usuario_id), cantidad=revocadas.cantidad
+    )
+    return f"Sesiones cerradas: {revocadas.cantidad}"
+
+
+async def purgar_sesiones(
+    argumentos: argparse.Namespace, casos: CasosDeUso, ahora: datetime
+) -> str:
+    cantidad = await casos.purgar_sesiones_vencidas.ejecutar(ahora)
+    return f"Sesiones vencidas borradas: {cantidad}"
```

## Paso 4: Correr los tests y ver que pasan

Run: `uv run pytest tests/unitarios/cli/test_comandos_de_identidad.py -v && uv run ruff check && uv run ruff format --check && uv run mypy && uv run pytest`
Expected: PASS, ruff y mypy limpios, y la suite completa en `469 passed`

## Paso 5: Commit

```bash
git add src/minutas/cli/__main__.py src/minutas/cli/comandos.py tests/unitarios/cli/test_comandos_de_identidad.py
git commit -m "feat(identidad): consola para alta de admin, revocar y purgar sesiones" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```
