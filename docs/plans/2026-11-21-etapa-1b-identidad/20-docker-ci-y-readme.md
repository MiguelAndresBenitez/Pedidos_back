# Tarea 20: Compose, CI y README de la 1b

**Archivos:**
- Modificar: `.env.ejemplo`
- Modificar: `.github/workflows/ci.yml`
- Modificar: `README.md`
- Modificar: `compose.yaml`

---

## Decisiones de diseño

**Compose:** la API recibe `MINUTAS_GOOGLE_CLIENT_ID` y `MINUTAS_ORIGENES_PERMITIDOS` desde `.env` (si faltan, Compose no arranca y dice cuál) y `MINUTAS_URL_DE_IMAGENES`, con el valor por defecto.

**CI:** suma la invitación de un admin por consola dentro del contenedor, que el panel responda 401 sin sesión y la purga. El login real necesita Google: lo cubren los tests con el verificador falso.

**README:** los comandos nuevos (con cron para la purga), cómo funciona el login (nonce, cookie `Secure` siempre, `Origin`, `If-Match`, el límite del cuerpo en el proxy) y el pendiente conocido: dar de baja a un admin todavía no tiene comando, y mientras tanto el superusuario borra la membresía a mano.

**¿Por qué verificación y no TDD?** Es configuración sin lógica propia.

---

## Paso 1: Cambiar Compose y el entorno de ejemplo

`compose.yaml` (cambios):

```diff
@@ -36,6 +36,9 @@ services:
       MINUTAS_URL_BASE_DE_DATOS: postgresql+asyncpg://minutas_app:${MINUTAS_CLAVE_APP}@db:5432/minutas
       MINUTAS_NIVEL_DE_REGISTRO: ${MINUTAS_NIVEL_DE_REGISTRO:-INFO}
       MINUTAS_ENTORNO: desarrollo
+      MINUTAS_GOOGLE_CLIENT_ID: ${MINUTAS_GOOGLE_CLIENT_ID:?falta MINUTAS_GOOGLE_CLIENT_ID en .env}
+      MINUTAS_ORIGENES_PERMITIDOS: ${MINUTAS_ORIGENES_PERMITIDOS:?falta MINUTAS_ORIGENES_PERMITIDOS en .env}
+      MINUTAS_URL_DE_IMAGENES: ${MINUTAS_URL_DE_IMAGENES:-/api/v1/imagenes}
     volumes:
       - imagenes:/var/lib/minutas/imagenes
     ports:
```

`.env.ejemplo` (cambios):

```diff
@@ -5,3 +5,10 @@ MINUTAS_CLAVE_OWNER=cambiar-owner
 MINUTAS_CLAVE_APP=cambiar-app
 MINUTAS_NIVEL_DE_REGISTRO=INFO
 PUERTO_DB=5432
+# Client ID del botón de Google (consola de Google Cloud > Credenciales). Con el de ejemplo
+# la API arranca, pero ningún login funciona.
+MINUTAS_GOOGLE_CLIENT_ID=cambiar.apps.googleusercontent.com
+# Orígenes desde los que se aceptan escrituras (control CSRF), separados por comas.
+MINUTAS_ORIGENES_PERMITIDOS=https://morfeed.app,https://localhost:5173
+# En producción, la URL completa: https://morfeed.app/api/v1/imagenes
+MINUTAS_URL_DE_IMAGENES=/api/v1/imagenes
```

## Paso 2: Sumar la invitación de un admin a la CI

`.github/workflows/ci.yml` (cambios):

```diff
@@ -41,6 +41,16 @@ jobs:
           --slug demo --nombre Demo --whatsapp "0351 15 512-3456"
       - name: Tienda pública
         run: curl --fail --silent --show-error http://127.0.0.1:8000/api/v1/tiendas/demo
+      - name: Invitación de un admin por consola
+        run: >-
+          docker compose exec -T api python -m minutas.cli alta-admin
+          --slug demo --email admin@ejemplo.com
+      - name: El panel pide sesión
+        run: >-
+          test "$(curl --silent --output /dev/null --write-out '%{http_code}'
+          http://127.0.0.1:8000/api/v1/panel/local)" = 401
+      - name: Purga de sesiones
+        run: docker compose exec -T api python -m minutas.cli purgar-sesiones
       - name: Logs
         if: failure()
         run: docker compose logs
```

## Paso 3: Documentar en el README

`README.md` (cambios):

```diff
@@ -35,4 +35,14 @@ docker compose exec api python -m minutas.cli cambiar-zona-horaria --slug la-esq
 docker compose exec api python -m minutas.cli --help
 ```
 
-Comandos: `alta-local`, `cambiar-slug`, `cambiar-zona-horaria`, `suspender-local` y `reactivar-local`.
+Comandos: `alta-local`, `cambiar-slug`, `cambiar-zona-horaria`, `suspender-local`, `reactivar-local`, `alta-admin`, `revocar-sesiones` y `purgar-sesiones`. `purgar-sesiones` borra las sesiones vencidas: en el servidor se programa con cron, por ejemplo una vez por día.
+
+## Login del panel
+
+- El panel pide un `nonce` (`POST /api/v1/auth/nonce`), se lo pasa al botón de Google y manda la credencial a `POST /api/v1/auth/google`. La API la verifica contra `MINUTAS_GOOGLE_CLIENT_ID` y el nonce de la cookie. La respuesta del login borra la cookie del nonce, así el navegador no lo reusa; el servidor no recuerda los nonces, que vencen a los 15 minutos.
+- Solo entra un email que el owner invitó con `alta-admin`; el primer login vincula la cuenta de Google.
+- La sesión vive en la cookie `__Host-sesion` (`Secure` siempre: fuera de Chrome y Firefox en `localhost`, el front necesita HTTPS) y vence tras 7 días sin uso o a los 30 días.
+- Toda escritura tiene que traer una cabecera `Origin` que esté en `MINUTAS_ORIGENES_PERMITIDOS`; si no, responde `403 origen_no_permitido`.
+- Las escrituras del panel exigen `If-Match` con la versión que devolvió el `ETag`: sin ella, `428`; con una vieja, `409`.
+- En producción el proxy tiene que limitar el cuerpo de las solicitudes (por ejemplo `client_max_body_size 3m` en nginx).
+- Dar de baja a un admin todavía no tiene comando: `revocar-sesiones` cierra sus sesiones, pero con la misma cuenta de Google vuelve a entrar. Hasta que exista, el owner borra la membresía a mano con el superusuario de la base (`postgres`): `minutas_owner` también pasa por RLS (`FORCE`) y `membresias` no tiene política de `DELETE`.
```

## Paso 4: Verificar con Docker

```bash
cp .env.ejemplo .env
docker compose up --build --detach --wait api
docker compose exec -T api python -m minutas.cli alta-local --slug demo --nombre Demo --whatsapp "0351 15 512-3456"
docker compose exec -T api python -m minutas.cli alta-admin --slug demo --email admin@ejemplo.com
docker compose exec -T api python -m minutas.cli purgar-sesiones
curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8000/api/v1/panel/local
curl -s -X POST -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8000/api/v1/auth/nonce
curl -s -i -X POST -H 'Origin: https://morfeed.app' http://127.0.0.1:8000/api/v1/auth/nonce
curl -s -X POST -H 'Origin: https://morfeed.app' -H 'Content-Type: application/json' -d '{"credencial":"x"}' http://127.0.0.1:8000/api/v1/auth/google
docker compose down --volumes && rm .env
```

Expected:
- La consola imprime `Admin invitado en 'demo': ya puede entrar con Google` y `Sesiones vencidas borradas: 0`, con sus líneas JSON (`admin_invitado` con el `usuario_id`, y `comando_ejecutado` con el slug; nunca el email).
- `401` (el panel sin sesión) y `403` (un POST sin `Origin`).
- El nonce responde `{"nonce": "<64 hex>"}` con `set-cookie: __Host-nonce_de_login=...; HttpOnly; Max-Age=900; Path=/; SameSite=lax; Secure`.
- El login sin la cookie del nonce responde `401 token_invalido` en `problem+json`.

## Paso 5: Commit

```bash
git add .env.ejemplo .github/workflows/ci.yml README.md compose.yaml
git commit -m "ci(infra): variables de google, orígenes e imágenes, y la invitación de un admin en la ci" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```
