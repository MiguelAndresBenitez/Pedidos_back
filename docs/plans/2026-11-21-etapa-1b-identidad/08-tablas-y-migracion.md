# Tarea 8: Tablas, migración 0003 y políticas de membresías

**Archivos:**
- Crear: `migraciones/versions/0003_identidad.py`
- Crear: `src/minutas/identidad/infraestructura/tablas.py`
- Crear: `tests/soporte/locales_en_base.py`
- Modificar: `migraciones/env.py`
- Modificar: `tests/soporte/esquema.py`
- Test: `tests/integracion/test_migraciones.py`
- Test: `tests/integracion/test_politicas_de_membresias.py`

---

## Decisiones de diseño

**`usuarios`** (plataforma, sin RLS): `google_sub` UNIQUE y el email único **solo entre pendientes** con un índice parcial, `uq_usuarios_email_pendiente ... WHERE google_sub IS NULL`. No sirve `UNIQUE (google_sub, email)`: con `sub` nulo, Postgres acepta emails repetidos.

**`sesiones`** (plataforma): `hash_del_token` UNIQUE, `usuario_id` con índice e `ip` de tipo `inet`.

**`membresias`** (RLS por operación, como `locales`): lectura abierta (el login y la sesión la leen antes de saber el local), `INSERT` y `UPDATE` solo con `local_id = app.local_id`, sin política de `DELETE`. La clave es `(usuario_id, local_id)` y además `usuario_id` es único: cuando exista "elegir local", se quita solo esa restricción. La FK a `locales` ignora el RLS y garantiza que el local exista.

**Las sentencias de RLS están escritas en la migración**, como en la 0002: una migración no importa código de la app.

**`tests/soporte/locales_en_base.py`** da de alta un local con SQL crudo para los tests de integración de otros contextos.

---

## Paso 1: Escribir el test que falla

`tests/integracion/test_migraciones.py` (cambios):

```diff
@@ -9,7 +9,7 @@ from soporte.esquema import crear_configuracion_alembic
 
 pytestmark = pytest.mark.integracion
 
-TABLAS_DE_LA_APP = ["franjas_horarias", "locales"]
+TABLAS_DE_LA_APP = ["franjas_horarias", "locales", "membresias", "sesiones", "usuarios"]
 
 
 async def consultar_version_y_duenio(dsn: str) -> tuple[str | None, str | None]:
@@ -38,7 +38,7 @@ async def listar_tablas_con_permisos_de_app(dsn: str) -> list[str]:
     return [fila["tablename"] for fila in filas]
 
 
-def test_migrar_hasta_head_deja_la_version_0002_con_owner_como_duenio(
+def test_migrar_hasta_head_deja_la_version_0003_con_owner_como_duenio(
     base_de_prueba: BaseDePrueba,
 ) -> None:
     configuracion = crear_configuracion_alembic(base_de_prueba.url_owner())
@@ -49,7 +49,7 @@ def test_migrar_hasta_head_deja_la_version_0002_con_owner_como_duenio(
     finally:
         command.downgrade(configuracion, "base")
 
-    assert version == "0002"
+    assert version == "0003"
     assert duenio == "minutas_owner"
```

`tests/integracion/test_politicas_de_membresias.py`:

```python
from typing import Any, cast

import pytest
from sqlalchemy import CursorResult, text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from minutas.compartido.dominio.local_id import LocalId
from minutas.compartido.infraestructura.unidad_de_trabajo_sqlalchemy import (
    UnidadDeTrabajoDePlataformaSQLAlchemy,
    UnidadDeTrabajoSQLAlchemy,
)
from soporte.locales_en_base import insertar_local

pytestmark = pytest.mark.integracion

type Fabrica = async_sessionmaker[AsyncSession]

INSERTAR_USUARIO = text("INSERT INTO usuarios (id, email) VALUES (gen_random_uuid(), :email)")
INSERTAR_MEMBRESIA = text(
    "INSERT INTO membresias (usuario_id, local_id, rol) "
    "SELECT id, :local_id, 'admin' FROM usuarios WHERE email = :email"
)
CONTAR = text("SELECT count(*) FROM membresias")
BORRAR = text("DELETE FROM membresias")


async def admin_de(fabrica: Fabrica, local_id: LocalId, email: str) -> None:
    async with UnidadDeTrabajoSQLAlchemy(fabrica, local_id) as unidad:
        await unidad.sesion.execute(INSERTAR_USUARIO, {"email": email})
        await unidad.sesion.execute(
            INSERTAR_MEMBRESIA, {"local_id": local_id.valor, "email": email}
        )
        await unidad.confirmar()


async def test_leer_membresias_sin_local_fijado_ve_todas(fabrica_de_sesiones: Fabrica) -> None:
    for slug in ("local-a", "local-b"):
        local_id = await insertar_local(fabrica_de_sesiones, slug)
        await admin_de(fabrica_de_sesiones, local_id, f"admin@{slug}.com")

    async with UnidadDeTrabajoDePlataformaSQLAlchemy(fabrica_de_sesiones) as unidad:
        assert await unidad.sesion.scalar(CONTAR) == 2


async def test_escribir_membresia_sin_local_fijado_falla(fabrica_de_sesiones: Fabrica) -> None:
    local_id = await insertar_local(fabrica_de_sesiones, "local-a")
    with pytest.raises(DBAPIError, match=r"app\.local_id|type uuid"):
        async with UnidadDeTrabajoDePlataformaSQLAlchemy(fabrica_de_sesiones) as unidad:
            await unidad.sesion.execute(INSERTAR_USUARIO, {"email": "ana@ejemplo.com"})
            await unidad.sesion.execute(
                INSERTAR_MEMBRESIA, {"local_id": local_id.valor, "email": "ana@ejemplo.com"}
            )


async def test_escribir_membresia_de_otro_local_falla(fabrica_de_sesiones: Fabrica) -> None:
    propio = await insertar_local(fabrica_de_sesiones, "local-a")
    ajeno = await insertar_local(fabrica_de_sesiones, "local-b")
    with pytest.raises(DBAPIError, match="row-level security"):
        async with UnidadDeTrabajoSQLAlchemy(fabrica_de_sesiones, propio) as unidad:
            await unidad.sesion.execute(INSERTAR_USUARIO, {"email": "ana@ejemplo.com"})
            await unidad.sesion.execute(
                INSERTAR_MEMBRESIA, {"local_id": ajeno.valor, "email": "ana@ejemplo.com"}
            )


async def test_borrar_membresias_no_borra_ninguna(fabrica_de_sesiones: Fabrica) -> None:
    local_id = await insertar_local(fabrica_de_sesiones, "local-a")
    await admin_de(fabrica_de_sesiones, local_id, "ana@ejemplo.com")

    async with UnidadDeTrabajoSQLAlchemy(fabrica_de_sesiones, local_id) as unidad:
        resultado = cast(CursorResult[Any], await unidad.sesion.execute(BORRAR))
        await unidad.confirmar()

    assert resultado.rowcount == 0


INSERTAR_PENDIENTE = text("INSERT INTO usuarios (id, email) VALUES (gen_random_uuid(), :email)")
INSERTAR_VINCULADO = text(
    "INSERT INTO usuarios (id, email, google_sub) VALUES (gen_random_uuid(), :email, :sub)"
)


async def test_dos_pendientes_con_el_mismo_email_chocan(fabrica_de_sesiones: Fabrica) -> None:
    async with UnidadDeTrabajoDePlataformaSQLAlchemy(fabrica_de_sesiones) as unidad:
        await unidad.sesion.execute(INSERTAR_PENDIENTE, {"email": "ana@ejemplo.com"})
        with pytest.raises(IntegrityError, match="uq_usuarios_email_pendiente"):
            await unidad.sesion.execute(INSERTAR_PENDIENTE, {"email": "ana@ejemplo.com"})


async def test_vinculados_y_un_pendiente_pueden_compartir_email(
    fabrica_de_sesiones: Fabrica,
) -> None:
    async with UnidadDeTrabajoDePlataformaSQLAlchemy(fabrica_de_sesiones) as unidad:
        for sub in ("sub-1", "sub-2"):
            await unidad.sesion.execute(INSERTAR_VINCULADO, {"email": "ana@ej.com", "sub": sub})
        await unidad.sesion.execute(INSERTAR_PENDIENTE, {"email": "ana@ej.com"})
        await unidad.confirmar()
```

`tests/soporte/esquema.py` (cambios):

```diff
@@ -10,7 +10,7 @@ from soporte.base_de_prueba import BaseDePrueba
 
 RAIZ = Path(__file__).resolve().parents[2]
 # TRUNCATE no pasa por RLS: el owner vacía todo sin fijar un local.
-VACIAR_TABLAS = "TRUNCATE locales, franjas_horarias"
+VACIAR_TABLAS = "TRUNCATE locales, franjas_horarias, usuarios, sesiones, membresias"
 
 
 def crear_configuracion_alembic(url: str) -> Config:
```

`tests/soporte/locales_en_base.py`:

```python
"""Alta mínima de un local con SQL crudo, para los tests de integración de otros contextos."""

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from minutas.compartido.dominio.local_id import LocalId
from minutas.compartido.infraestructura.unidad_de_trabajo_sqlalchemy import (
    UnidadDeTrabajoSQLAlchemy,
)

INSERTAR_LOCAL = text(
    "INSERT INTO locales (id, slug, nombre, whatsapp, color, ofrece_delivery, ofrece_retiro, "
    "zona_horaria, hora_de_corte, estado, version) VALUES (:id, :slug, 'Local', "
    "'5493515123456', '#000000', true, false, 'UTC', '06:00', 'activo', 0)"
)


async def insertar_local(fabrica: async_sessionmaker[AsyncSession], slug: str) -> LocalId:
    """Con el local fijado: la política `alta_propia` lo exige."""
    local_id = LocalId.generar()
    async with UnidadDeTrabajoSQLAlchemy(fabrica, local_id) as unidad:
        await unidad.sesion.execute(INSERTAR_LOCAL, {"id": local_id.valor, "slug": slug})
        await unidad.confirmar()
    return local_id
```

## Paso 2: Correr el test y ver que falla

Run: `uv run pytest tests/integracion/test_migraciones.py tests/integracion/test_politicas_de_membresias.py -v`
Expected: FAIL con `ModuleNotFoundError: No module named 'soporte.locales_en_base'`

## Paso 3: Implementación

`migraciones/env.py` (cambios):

```diff
@@ -8,10 +8,11 @@ from sqlalchemy.ext.asyncio import create_async_engine
 
 from minutas.compartido.infraestructura.configuracion import ConfiguracionDeMigraciones
 from minutas.compartido.infraestructura.metadata import METADATA
+from minutas.identidad.infraestructura import tablas as tablas_de_identidad
 from minutas.locales.infraestructura import tablas as tablas_de_locales
 
 # Importar los módulos de tablas las registra en METADATA, que Alembic compara con la base.
-CONTEXTOS_CON_TABLAS = (tablas_de_locales,)
+CONTEXTOS_CON_TABLAS = (tablas_de_locales, tablas_de_identidad)
 
 
 def obtener_url() -> str:
```

`migraciones/versions/0003_identidad.py`:

```python
"""Identidad: usuarios y sesiones de plataforma, y membresías con RLS por operación."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

AHORA = sa.text("now()")
DEL_LOCAL = "local_id = current_setting('app.local_id')::uuid"

# Como `locales`: el login y la sesión la leen antes de saber el local; se escribe solo con
# ese local fijado y no se borra. Copiadas acá: la migración no depende del código de la app.
AISLAMIENTO_DE_MEMBRESIAS = [
    "ALTER TABLE membresias ENABLE ROW LEVEL SECURITY",
    "ALTER TABLE membresias FORCE ROW LEVEL SECURITY",
    "CREATE POLICY lectura_abierta ON membresias FOR SELECT USING (true)",
    f"CREATE POLICY alta_en_el_local ON membresias FOR INSERT WITH CHECK ({DEL_LOCAL})",
    f"CREATE POLICY cambio_en_el_local ON membresias FOR UPDATE "
    f"USING ({DEL_LOCAL}) WITH CHECK ({DEL_LOCAL})",
]


def upgrade() -> None:
    op.create_table(
        "usuarios",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("email", sa.Text(), nullable=False),
        sa.Column("google_sub", sa.Text(), nullable=True),
        sa.Column("creado_en", sa.DateTime(timezone=True), server_default=AHORA, nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_usuarios")),
        sa.UniqueConstraint("google_sub", name=op.f("uq_usuarios_google_sub")),
    )
    op.create_index(
        "uq_usuarios_email_pendiente",
        "usuarios",
        ["email"],
        unique=True,
        postgresql_where=sa.text("google_sub IS NULL"),
    )
    op.create_table(
        "sesiones",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("usuario_id", sa.Uuid(), nullable=False),
        sa.Column("hash_del_token", sa.Text(), nullable=False),
        sa.Column("creada_en", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ultimo_uso_en", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expira_en", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ip", postgresql.INET(), nullable=True),
        sa.Column("user_agent", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(
            ["usuario_id"], ["usuarios.id"], name=op.f("fk_sesiones_usuario_id_usuarios")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_sesiones")),
        sa.UniqueConstraint("hash_del_token", name=op.f("uq_sesiones_hash_del_token")),
    )
    op.create_index(op.f("ix_sesiones_usuario_id"), "sesiones", ["usuario_id"], unique=False)
    op.create_table(
        "membresias",
        sa.Column("usuario_id", sa.Uuid(), nullable=False),
        sa.Column("local_id", sa.Uuid(), nullable=False),
        sa.Column("rol", sa.Text(), nullable=False),
        sa.Column("creada_en", sa.DateTime(timezone=True), server_default=AHORA, nullable=False),
        sa.CheckConstraint("rol IN ('admin')", name=op.f("ck_membresias_rol")),
        sa.ForeignKeyConstraint(
            ["local_id"], ["locales.id"], name=op.f("fk_membresias_local_id_locales")
        ),
        sa.ForeignKeyConstraint(
            ["usuario_id"], ["usuarios.id"], name=op.f("fk_membresias_usuario_id_usuarios")
        ),
        sa.PrimaryKeyConstraint("usuario_id", "local_id", name=op.f("pk_membresias")),
        sa.UniqueConstraint("usuario_id", name=op.f("uq_membresias_usuario_id")),
    )
    op.create_index(op.f("ix_membresias_local_id"), "membresias", ["local_id"], unique=False)
    for sentencia in AISLAMIENTO_DE_MEMBRESIAS:
        op.execute(sentencia)


def downgrade() -> None:
    op.drop_table("membresias")
    op.drop_table("sesiones")
    op.drop_table("usuarios")
```

`src/minutas/identidad/infraestructura/tablas.py`:

```python
"""Tablas de Identidad: `usuarios` y `sesiones` de plataforma; `membresias` con RLS."""

from sqlalchemy import (
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Index,
    PrimaryKeyConstraint,
    Table,
    Text,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import INET

from minutas.compartido.infraestructura.metadata import METADATA

USUARIOS = Table(
    "usuarios",
    METADATA,
    Column("id", Uuid, primary_key=True),
    Column("email", Text, nullable=False),
    Column("google_sub", Text, unique=True),
    Column("creado_en", DateTime(timezone=True), nullable=False, server_default=func.now()),
    # El email identifica a alguien solo hasta su primer login: es único entre los pendientes.
    Index(
        "uq_usuarios_email_pendiente",
        "email",
        unique=True,
        postgresql_where=text("google_sub IS NULL"),
    ),
)

SESIONES = Table(
    "sesiones",
    METADATA,
    Column("id", Uuid, primary_key=True),
    Column("usuario_id", Uuid, ForeignKey("usuarios.id"), nullable=False, index=True),
    Column("hash_del_token", Text, nullable=False, unique=True),
    Column("creada_en", DateTime(timezone=True), nullable=False),
    Column("ultimo_uso_en", DateTime(timezone=True), nullable=False),
    Column("expira_en", DateTime(timezone=True), nullable=False),
    Column("ip", INET),
    Column("user_agent", Text),
)

MEMBRESIAS = Table(
    "membresias",
    METADATA,
    Column("usuario_id", Uuid, ForeignKey("usuarios.id"), nullable=False),
    Column("local_id", Uuid, ForeignKey("locales.id"), nullable=False, index=True),
    Column("rol", Text, nullable=False),
    Column("creada_en", DateTime(timezone=True), nullable=False, server_default=func.now()),
    PrimaryKeyConstraint("usuario_id", "local_id"),
    # Un usuario administra un solo local; se quita cuando exista "elegir local".
    UniqueConstraint("usuario_id"),
    CheckConstraint("rol IN ('admin')", name="rol"),
)
```

## Paso 4: Correr los tests y ver que pasan

Run: `uv run pytest tests/integracion/test_migraciones.py tests/integracion/test_politicas_de_membresias.py -v && uv run ruff check && uv run ruff format --check && uv run mypy && uv run pytest`
Expected: PASS, ruff y mypy limpios, y la suite completa en `371 passed`

## Paso 5: Commit

```bash
git add migraciones/env.py migraciones/versions/0003_identidad.py src/minutas/identidad/infraestructura/tablas.py tests/integracion/test_migraciones.py tests/integracion/test_politicas_de_membresias.py tests/soporte/esquema.py tests/soporte/locales_en_base.py
git commit -m "feat(infra): tablas de identidad, email único entre pendientes y rls de membresías" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```
