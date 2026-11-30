# Etapa 1b — Identidad: plan de implementación

> **Para Claude:** cargar cada archivo de tarea cuando toque. Usar el flujo de superpowers:executing-plans o superpowers:subagent-driven-development. Leer `docs/plans/00-conventions.md` antes de cada tarea.

**Objetivo:** que el admin que el owner invitó por consola entre al panel con Google y configure su local, sobre los casos de uso del admin de la 1a.

**Arquitectura:** el contexto Identidad sobre la 1a, según el diseño revisado de la 1b (PR #3), cuyas decisiones se respetan.
- **Dominio:** usuario pendiente o vinculado (`ingresar_con`), `Email`, `Token`, `Sesion` con sus dos vencimientos, `PoliticaDeSesiones`, `Rol`, `Membresia` y `habilitar`, la única regla de quién entra al panel.
- **Aplicación:** nonce, login con Google atado al nonce, sesión vigente (sesión, membresía y rol en una transacción), logout, alta de admin atómica, revocar y purgar sesiones. Puertos para verificar la credencial, generar tokens y preguntar por un local sin importar Locales.
- **Persistencia:** `usuarios` (email único solo entre pendientes), `sesiones` y `membresias` con RLS por operación. Migración `0003`.
- **Locales:** versión esperada al leer (`VersionDelLocal`) y la vista del panel (`PanelDisponible`/`PanelSuspendido`) que devuelven los casos de uso del admin.
- **Entradas:** `/api/v1/auth` (nonce, google, me, logout), `/api/v1/panel` con la sesión aplicada a todo el router y `ETag`/`If-Match` obligatorio, la subida de imágenes por stream, el control de `Origin` y los comandos `alta-admin`, `revocar-sesiones` y `purgar-sesiones`.

**Stack nuevo:** `google-auth`, `httpx` (certificados de Google), `python-multipart`; `cryptography` para los tests.

**Spec:** `docs/superpowers/specs/2026-11-03-etapa-1-identidad-y-locales-design.md` (Secciones 3 y 4 de la 1b) y la convención de cuerpos de `docs/superpowers/specs/2026-10-07-backend-minutas-design.md`. El dominio público es `morfeed.app`.

**Revisión DDD/OOP (Opus y Sonnet) aplicada:**
- La subida acota el cuerpo entero y los encabezados de cada parte, y lee el archivo recién después de comparar la versión y la suspensión.
- El nonce se borra también ante un error inesperado.
- El verificador de Google no da 500 con respuestas rotas, renueva ante un `kid` desconocido y falla rápido sin Google.
- Una sola regla para habilitar el acceso al panel, y un puerto de solo lectura para las membresías de la unidad de plataforma.
- La sesión vigente solo escribe si el último uso se movió, y el login cierra la sesión anterior del navegador.
- Pruebas de concurrencia del último uso y de aislamiento entre locales que discriminan, y tests de arquitectura.
- `VersionRequerida` en el borde HTTP; `PoliticaDeSesiones` valida sus plazos; la consola registra el `usuario_id`.

**Código verificado:** el plan sale de un prototipo armado tarea por tarea, con un commit por tarea: cada test se vio fallar con el mensaje indicado y pasar con el código del plan, con ruff, `ruff format`, `mypy --strict` y la suite completa en verde en cada paso (471 tests al final, los de integración contra PostgreSQL 17). Además, `docker compose up` con el alta de local y de admin por consola, la purga, el panel sin sesión (401), una escritura sin `Origin` (403), el nonce con su cookie y un login sin la cookie del nonce (`401 token_invalido`).

---

## Tareas

| # | Tarea | Archivo | Estado |
|---|-------|---------|--------|
| 1 | Dependencias, configuración y composición sin la capa HTTP | [01-dependencias-y-configuracion.md](01-dependencias-y-configuracion.md) | Pendiente |
| 2 | El día de las franjas como código de texto | [02-dias-como-texto.md](02-dias-como-texto.md) | Pendiente |
| 3 | Errores 428 y 503, y parámetros ocultos en los errores de base | [03-errores-428-y-503.md](03-errores-428-y-503.md) | Pendiente |
| 4 | Email, usuario pendiente o vinculado, rol y membresía | [04-usuario-y-membresia.md](04-usuario-y-membresia.md) | Pendiente |
| 5 | Token, política de sesiones y sesión | [05-token-y-sesion.md](05-token-y-sesion.md) | Pendiente |
| 6 | Puertos de Identidad, nonce, login, sesión vigente y logout | [06-login-y-sesion-vigente.md](06-login-y-sesion-vigente.md) | Pendiente |
| 7 | Alta de admin, revocar y purgar sesiones | [07-casos-del-owner.md](07-casos-del-owner.md) | Pendiente |
| 8 | Tablas, migración 0003 y políticas de membresías | [08-tablas-y-migracion.md](08-tablas-y-migracion.md) | Pendiente |
| 9 | Repositorios y unidades de trabajo de Identidad | [09-repositorios-de-identidad.md](09-repositorios-de-identidad.md) | Pendiente |
| 10 | Verificador de Google con nonce y generador de tokens | [10-verificador-de-google.md](10-verificador-de-google.md) | Pendiente |
| 11 | Versión esperada al leer el local | [11-version-del-local.md](11-version-del-local.md) | Pendiente |
| 12 | Vista del panel y casos de uso del admin que la devuelven | [12-vista-del-panel.md](12-vista-del-panel.md) | Pendiente |
| 13 | Identidad en la raíz de composición | [13-composicion.md](13-composicion.md) | Pendiente |
| 14 | Control de Origin en toda escritura | [14-control-de-origen.md](14-control-de-origen.md) | Pendiente |
| 15 | Rutas de autenticación y cookies | [15-rutas-de-auth.md](15-rutas-de-auth.md) | Pendiente |
| 16 | Rutas del panel con ETag e If-Match | [16-rutas-del-panel.md](16-rutas-del-panel.md) | Pendiente |
| 17 | Subida de imágenes leyendo el stream | [17-subida-por-stream.md](17-subida-por-stream.md) | Pendiente |
| 18 | Consola: alta de admin, revocar y purgar sesiones | [18-consola-de-la-1b.md](18-consola-de-la-1b.md) | Pendiente |
| 19 | Pruebas de punta a punta de la 1b | [19-punta-a-punta.md](19-punta-a-punta.md) | Pendiente |
| 20 | Compose, CI y README de la 1b | [20-docker-ci-y-readme.md](20-docker-ci-y-readme.md) | Pendiente |

## Dependencias

- **Pendientes del diseño:** la 1 y la 2 van primero (la composición sin la capa HTTP y el día como texto).
- **Base:** la 3 depende de la 1.
- **Dominio de Identidad:** de la 4 a la 7 en orden.
- **Persistencia:** la 8 depende de la 4; la 9 de la 7 y la 8; la 10 de la 5 y la 3.
- **Locales:** la 11 y la 12 en orden; no dependen de Identidad.
- **Entradas:** la 13 depende de la 9, la 10 y la 12; de la 14 a la 17 en orden después de la 13 (todas tocan `api/`); la 18 depende de la 13.
- **Cierre:** la 19 depende de la 17 y la 18; la 20 de la 18.

Orden recomendado: correlativo, de la 1 a la 20.

## Criterio de cierre de la etapa 1b

- `uv run ruff check`, `uv run ruff format --check`, `uv run mypy` y `uv run pytest` pasan, sin ningún `# type: ignore`.
- La prueba de punta a punta pasa contra PostgreSQL real: alta de local y de admin por consola, nonce y login, horarios y logo con `If-Match`, la tienda con el cambio y la revocación de sesiones.
- Un admin no ve ni modifica nada de otro local aunque mande otro id, probado contra PostgreSQL real.
- Las políticas de `membresias` están probadas (lectura sin local, ninguna escritura sin él ni con el de otro, ningún borrado), el alta de admin es atómica y el índice de email pendiente rechaza dos pendientes y deja convivir a los vinculados.
- El último uso no se pisa con dos solicitudes a la vez, y la purga coincide con la vigencia del dominio.
- El adaptador de Google rechaza firma ajena, otra audiencia, otro emisor, token vencido, email sin verificar, sin `nonce` u otro `nonce`, sin usar la red; ningún error suyo sale como 500.
- El login no revela quién está dado de alta; una sesión vencida da 401 y borra la cookie; el logout sin sesión da 204; el nonce se borra aunque el login falle.
- Toda escritura sin un `Origin` permitido da `403`; una escritura del panel sin `If-Match` da `428` y con una versión vieja `409`; una subida de más de 2 MB se corta con `422` aunque no traiga `Content-Length` ni venga en el campo `archivo`, y sin sesión no se lee.
- Ni el token, ni su hash, ni el email llegan a los logs.
- `composicion.py` no importa la capa HTTP, Identidad no importa Locales (tests de arquitectura) y la tienda responde los días como texto.
- `alembic check` no encuentra diferencias.
- Con `docker compose up --build`: la invitación de un admin por consola, la purga, el panel sin sesión con 401 y logs en JSON.
- Revisión con `ddd-workflow:code-review` sin hallazgos bloqueantes.

## Fuera de esta etapa

- Más de un local por usuario ("elegir local") y otros roles.
- Dar de baja a un admin: `revocar-sesiones` cierra sus sesiones, pero con la misma cuenta de Google vuelve a entrar. Mientras tanto, el superusuario borra la membresía a mano (README).
- Borrar un usuario pendiente que quedó huérfano (su email lo tomó un vinculado).
- Partir `Servicios` y `CasosDeUso` por contexto cuando crezcan con las etapas 3 y 4.
