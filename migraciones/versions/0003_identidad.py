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
