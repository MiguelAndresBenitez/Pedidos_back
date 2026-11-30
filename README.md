# Minutas — backend

API del SaaS de pedidos online Minutas. Diseño en `docs/superpowers/specs/`, planes en `docs/plans/`.

## Requisitos

uv y Docker (ver `docs/plans/2026-10-28-etapa-0-fundaciones/00-prerrequisitos.md`).

## Desarrollo

```bash
uv sync
uv run pre-commit install
uv run pytest            # los tests de integración levantan PostgreSQL con Docker
```

## Levantar con Docker Compose

```bash
cp .env.ejemplo .env     # y cambiar las contraseñas
docker compose up --build
curl localhost:8000/salud
```

Las contraseñas solo pueden tener letras, números, `-` y `_`: van dentro de URLs de conexión.
Los roles se crean con el volumen vacío: si cambiás claves después del primer arranque, corré `docker compose down -v`.

## Operaciones del owner

La consola corre dentro del contenedor de la API, con su misma configuración:

```bash
docker compose exec api python -m minutas.cli alta-local --slug la-esquina --nombre "La Esquina" --whatsapp "0351 15 512-3456"
docker compose exec api python -m minutas.cli cambiar-zona-horaria --slug la-esquina --zona America/Santiago
docker compose exec api python -m minutas.cli --help
```

Comandos: `alta-local`, `cambiar-slug`, `cambiar-zona-horaria`, `suspender-local`, `reactivar-local`, `alta-admin`, `revocar-sesiones` y `purgar-sesiones`. `purgar-sesiones` borra las sesiones vencidas: en el servidor se programa con cron, por ejemplo una vez por día.

## Login del panel

- El panel pide un `nonce` (`POST /api/v1/auth/nonce`), se lo pasa al botón de Google y manda la credencial a `POST /api/v1/auth/google`. La API la verifica contra `MINUTAS_GOOGLE_CLIENT_ID` y el nonce de la cookie. La respuesta del login borra la cookie del nonce, así el navegador no lo reusa; el servidor no recuerda los nonces, que vencen a los 15 minutos.
- Solo entra un email que el owner invitó con `alta-admin`; el primer login vincula la cuenta de Google.
- La sesión vive en la cookie `__Host-sesion` (`Secure` siempre: fuera de Chrome y Firefox en `localhost`, el front necesita HTTPS) y vence tras 7 días sin uso o a los 30 días.
- Toda escritura tiene que traer una cabecera `Origin` que esté en `MINUTAS_ORIGENES_PERMITIDOS`; si no, responde `403 origen_no_permitido`.
- Las escrituras del panel exigen `If-Match` con la versión que devolvió el `ETag`: sin ella, `428`; con una vieja, `409`. Se acepta también el ETag débil (`W/"3"`) que deja un proxy que comprime (nginx con gzip): la versión no es un hash del cuerpo.
- En producción el proxy **tiene que** limitar el cuerpo de las solicitudes (por ejemplo `client_max_body_size 3m` en nginx). No es solo una segunda defensa: las rutas JSON leen el cuerpo entero antes de validar la sesión, así que sin ese límite cualquiera podría obligar a la API a leer cuerpos enormes.
- `alta-admin` con un email que ya tiene un usuario vinculado a Google: el login entra por el `sub` de ese usuario, así que la invitación nueva queda huérfana (aunque la consola diga que "ya puede entrar") y el usuario no ve el local nuevo. La regla es así por diseño. Para resolverlo, el owner crea la membresía para el usuario existente a mano con el superusuario de la base (`postgres`), igual que la baja de abajo.
- Dar de baja a un admin todavía no tiene comando: `revocar-sesiones` cierra sus sesiones, pero con la misma cuenta de Google vuelve a entrar. Hasta que exista, el owner borra la membresía a mano con el superusuario de la base (`postgres`): `minutas_owner` también pasa por RLS (`FORCE`) y `membresias` no tiene política de `DELETE`.
