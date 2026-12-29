# Tarea 19: Pruebas de punta a punta de la 1b

**Archivos:**
- Test: `tests/integracion/test_punta_a_punta.py`

---

## Decisiones de diseño

**¿Qué prueban?** Con la base, los repositorios, las imágenes y la API reales; Google es lo único falso (el verificador se reemplaza en `Servicios`):
- El objetivo de la 1b: alta de local y de admin por consola, nonce y login, `GET` del panel con su `ETag`, horarios y logo con `If-Match`, la tienda pública con el cambio, y la revocación de sesiones por consola, que deja al panel en 401.
- El aislamiento que pide el diseño: dos locales con un admin cada uno; el admin del primero manda el otro slug o id como parámetro, ve y modifica solo el suyo, y el otro local queda igual.

**¿Por qué pasan de entrada?** Son pruebas de aceptación sobre las tareas 1 a 18: no agregan código. Si fallan, hay una integración rota entre tareas.

---

## Paso 1: Escribir las pruebas

`tests/integracion/test_punta_a_punta.py` (cambios):

```diff
@@ -21,6 +21,7 @@ from minutas.locales.dominio.horario import Horario
 from minutas.locales.dominio.imagen import TipoDeImagen
 from minutas.locales.dominio.slug import Slug
 from soporte.base_de_prueba import BaseDePrueba
+from soporte.identidad_en_memoria import VerificadorFalso
 from soporte.reloj_fijo import RelojFijo
 
 pytestmark = pytest.mark.integracion
@@ -54,10 +55,23 @@ def configuracion(base_migrada: BaseDePrueba, tmp_path: Path) -> Configuracion:
 
 
 @pytest.fixture
-async def servicios(configuracion: Configuracion) -> AsyncIterator[Servicios]:
+def verificador() -> VerificadorFalso:
+    """Google es lo único falso: base, repositorios, imágenes y API son los reales."""
+    verificador = VerificadorFalso()
+    verificador.registrar("credencial-de-ana", "sub-de-ana", "ana@ejemplo.com")
+    verificador.registrar("credencial-de-beto", "sub-de-beto", "beto@ejemplo.com")
+    return verificador
+
+
+@pytest.fixture
+async def servicios(
+    configuracion: Configuracion, verificador: VerificadorFalso
+) -> AsyncIterator[Servicios]:
     # Reloj fijo con el local abierto: el horario lo deja cerrado un minuto por día.
     reloj = RelojFijo(datetime(2026, 11, 7, 15, 0, tzinfo=UTC))
-    servicios = replace(crear_servicios(configuracion), reloj=reloj)
+    servicios = replace(
+        crear_servicios(configuracion), reloj=reloj, verificador_de_identidad=verificador
+    )
     yield servicios
     await servicios.cerrar()
 
@@ -67,7 +81,9 @@ async def cliente(
     configuracion: Configuracion, servicios: Servicios
 ) -> AsyncIterator[httpx.AsyncClient]:
     transporte = httpx.ASGITransport(app=crear_app(configuracion, servicios))
-    async with httpx.AsyncClient(transport=transporte, base_url="http://prueba") as cliente:
+    async with httpx.AsyncClient(
+        transport=transporte, base_url="https://testserver", headers={"Origin": ORIGEN}
+    ) as cliente:
         yield cliente
 
 
@@ -101,3 +117,72 @@ async def test_local_dado_de_alta_por_consola_abre_su_tienda_y_se_suspende(
     assert await correr(["suspender-local", "--slug", "la-esquina"], servicios) == 0
     suspendida = await cliente.get("/api/v1/tiendas/la-esquina")
     assert suspendida.json() == {"disponible": False, "slug": "la-esquina"}
+
+
+async def test_admin_invitado_por_consola_configura_su_tienda_desde_el_panel(
+    servicios: Servicios, cliente: httpx.AsyncClient
+) -> None:
+    alta = ["alta-local", "--slug", "la-esquina", "--nombre", "La Esquina"]
+    assert await correr([*alta, "--whatsapp", "0351 15 512-3456"], servicios) == 0
+    admin = ["alta-admin", "--slug", "la-esquina", "--email", "ana@ejemplo.com"]
+    assert await correr(admin, servicios) == 0
+
+    await cliente.post("/api/v1/auth/nonce")
+    sesion = await cliente.post("/api/v1/auth/google", json={"credencial": "credencial-de-ana"})
+    assert sesion.json()["rol"] == "admin"
+
+    etag = (await cliente.get("/api/v1/panel/local")).headers["etag"]
+    franjas = [
+        {"dia": dia.name.lower(), "apertura": "06:00", "cierre": "05:59"} for dia in DiaDeLaSemana
+    ]
+    horarios = await cliente.put(
+        "/api/v1/panel/local/horarios", json={"franjas": franjas}, headers={"If-Match": etag}
+    )
+    assert horarios.json()["abierto_ahora"] is True
+    logo = await cliente.post(
+        "/api/v1/panel/local/logo",
+        files={"archivo": ("logo.png", foto(), "image/png")},
+        headers={"If-Match": horarios.headers["etag"]},
+    )
+    assert logo.status_code == 200
+
+    tienda = (await cliente.get("/api/v1/tiendas/la-esquina")).json()
+    assert tienda["abierto_ahora"] is True
+    assert tienda["logo_url"] == logo.json()["logo_url"]
+
+    assert await correr(["revocar-sesiones", "--email", "ana@ejemplo.com"], servicios) == 0
+    assert (await cliente.get("/api/v1/panel/local")).status_code == 401
+
+
+async def test_un_admin_no_ve_ni_modifica_otro_local(
+    servicios: Servicios, cliente: httpx.AsyncClient
+) -> None:
+    for slug, email in (("local-a", "ana@ejemplo.com"), ("local-b", "beto@ejemplo.com")):
+        alta = ["alta-local", "--slug", slug, "--nombre", slug, "--whatsapp", "5493515123456"]
+        assert await correr(alta, servicios) == 0
+        assert await correr(["alta-admin", "--slug", slug, "--email", email], servicios) == 0
+    await cliente.post("/api/v1/auth/nonce")
+    await cliente.post("/api/v1/auth/google", json={"credencial": "credencial-de-ana"})
+
+    panel = await cliente.get("/api/v1/panel/local", params={"slug": "local-b"})
+    assert panel.json()["slug"] == "local-a"
+    cuerpo = {
+        "nombre": "Cambiado por Ana",
+        "descripcion": None,
+        "direccion": None,
+        "whatsapp": "5493515123456",
+        "color": "#000000",
+        "modalidades": ["delivery"],
+    }
+    escrito = await cliente.put(
+        "/api/v1/panel/local/datos",
+        json=cuerpo,
+        headers={"If-Match": panel.headers["etag"]},
+        params={"local_id": "local-b"},
+    )
+    assert escrito.status_code == 200
+
+    otro = (await cliente.get("/api/v1/tiendas/local-b")).json()
+    propio = (await cliente.get("/api/v1/tiendas/local-a")).json()
+    assert otro["nombre"] == "local-b"
+    assert propio["nombre"] == "Cambiado por Ana"
```

## Paso 2: Correr las pruebas

Run: `uv run pytest tests/integracion/test_punta_a_punta.py -v`
Expected: PASS (3 passed): la de la 1a y las dos nuevas. Pasan de entrada porque no hay código nuevo; si fallan, hay una integración rota entre tareas

## Paso 3: Correr toda la calidad

Run: `uv run ruff check && uv run ruff format --check && uv run mypy && uv run pytest`
Expected: Todo verde, con la suite en `471 passed`

## Paso 4: Commit

```bash
git add tests/integracion/test_punta_a_punta.py
git commit -m "test(proyecto): punta a punta del panel de la 1b" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```
