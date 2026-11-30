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
