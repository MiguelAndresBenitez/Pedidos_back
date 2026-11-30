"""Repositorios de Identidad sobre SQLAlchemy Core, con mapeo explícito fila ↔ dominio."""

from datetime import datetime
from typing import Any, cast

from sqlalchemy import CursorResult, Executable, RowMapping, delete, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from minutas.compartido.dominio.local_id import LocalId
from minutas.compartido.infraestructura.errores_de_base import viola_restriccion
from minutas.identidad.dominio.email import Email
from minutas.identidad.dominio.errores import AdminYaInvitado
from minutas.identidad.dominio.identidad_verificada import IdentidadVerificada
from minutas.identidad.dominio.membresia import Membresia, Rol
from minutas.identidad.dominio.sesion import (
    INTERVALO_DE_REGISTRO_DE_USO,
    PoliticaDeSesiones,
    Sesion,
    SesionId,
)
from minutas.identidad.dominio.usuario import Usuario, UsuarioSinVincular, UsuarioVinculado
from minutas.identidad.dominio.usuario_id import UsuarioId
from minutas.identidad.infraestructura.tablas import MEMBRESIAS, SESIONES, USUARIOS

RESTRICCION_DE_EMAIL_PENDIENTE = "uq_usuarios_email_pendiente"


def _usuario(fila: RowMapping) -> Usuario:
    """Mapper: el `sub` guardado elige la variante."""
    usuario_id, email, sub = UsuarioId(fila["id"]), Email(fila["email"]), fila["google_sub"]
    return (
        UsuarioSinVincular(id=usuario_id, email=email)
        if sub is None
        else UsuarioVinculado(id=usuario_id, email=email, sub=sub)
    )


def _sub(usuario: Usuario) -> str | None:
    """Mapper (dominio → fila): solo el vinculado tiene `sub`."""
    match usuario:
        case UsuarioVinculado(sub=sub):
            return sub
        case UsuarioSinVincular():
            return None


class UsuariosSQLAlchemy:
    def __init__(self, sesion: AsyncSession) -> None:
        self._sesion = sesion

    async def obtener_por_identidad(self, identidad: IdentidadVerificada) -> Usuario | None:
        """El vinculado con ese `sub` gana; si no hay, el pendiente con ese email."""
        por_sub = USUARIOS.c.google_sub == identidad.sub
        pendiente = (USUARIOS.c.google_sub.is_(None)) & (USUARIOS.c.email == identidad.email.valor)
        consulta = (
            select(USUARIOS)
            .where(or_(por_sub, pendiente))
            # Con `google_sub` nulo la comparación da NULL, y DESC pone los NULL primero.
            .order_by(por_sub.desc().nulls_last())
            .limit(1)
        )
        fila = (await self._sesion.execute(consulta)).mappings().first()
        return None if fila is None else _usuario(fila)

    async def obtener_por_id(self, usuario_id: UsuarioId) -> Usuario | None:
        consulta = select(USUARIOS).where(USUARIOS.c.id == usuario_id.valor)
        fila = (await self._sesion.execute(consulta)).mappings().first()
        return None if fila is None else _usuario(fila)

    async def listar_por_email(self, email: Email) -> list[Usuario]:
        consulta = select(USUARIOS).where(USUARIOS.c.email == email.valor).order_by(USUARIOS.c.id)
        return [_usuario(fila) for fila in (await self._sesion.execute(consulta)).mappings()]

    async def agregar(self, usuario: Usuario) -> None:
        sentencia = insert(USUARIOS).values(
            id=usuario.id.valor, email=usuario.email.valor, google_sub=_sub(usuario)
        )
        try:
            await self._sesion.execute(sentencia)
        except IntegrityError as error:
            if viola_restriccion(error, RESTRICCION_DE_EMAIL_PENDIENTE):
                raise AdminYaInvitado("Ese email ya tiene una invitación pendiente") from error
            raise

    async def guardar(self, usuario: Usuario) -> None:
        await self._sesion.execute(
            update(USUARIOS)
            .where(USUARIOS.c.id == usuario.id.valor)
            .values(email=usuario.email.valor, google_sub=_sub(usuario))
        )


def _sesion(fila: RowMapping) -> Sesion:
    return Sesion(
        id=SesionId(fila["id"]),
        usuario_id=UsuarioId(fila["usuario_id"]),
        hash_del_token=fila["hash_del_token"],
        creada_en=fila["creada_en"],
        ultimo_uso_en=fila["ultimo_uso_en"],
        expira_en=fila["expira_en"],
        ip=None if fila["ip"] is None else str(fila["ip"]),
        user_agent=fila["user_agent"],
    )


class SesionesSQLAlchemy:
    def __init__(self, sesion: AsyncSession) -> None:
        self._sesion = sesion

    async def agregar(self, sesion: Sesion) -> None:
        await self._sesion.execute(
            insert(SESIONES).values(
                id=sesion.id.valor,
                usuario_id=sesion.usuario_id.valor,
                hash_del_token=sesion.hash_del_token,
                creada_en=sesion.creada_en,
                ultimo_uso_en=sesion.ultimo_uso_en,
                expira_en=sesion.expira_en,
                ip=sesion.ip,
                user_agent=sesion.user_agent,
            )
        )

    async def buscar_por_hash(self, hash_del_token: str) -> Sesion | None:
        consulta = select(SESIONES).where(SESIONES.c.hash_del_token == hash_del_token)
        fila = (await self._sesion.execute(consulta)).mappings().first()
        return None if fila is None else _sesion(fila)

    async def guardar_uso(self, sesion: Sesion) -> bool:
        """La condición está en el `UPDATE`: de dos solicitudes simultáneas, escribe una."""
        sentencia = (
            update(SESIONES)
            .where(
                SESIONES.c.id == sesion.id.valor,
                SESIONES.c.ultimo_uso_en <= sesion.ultimo_uso_en - INTERVALO_DE_REGISTRO_DE_USO,
            )
            .values(ultimo_uso_en=sesion.ultimo_uso_en)
        )
        return await self._contar(sentencia) == 1

    async def eliminar_por_hash(self, hash_del_token: str) -> None:
        await self._sesion.execute(
            delete(SESIONES).where(SESIONES.c.hash_del_token == hash_del_token)
        )

    async def eliminar_de_usuario(self, usuario_id: UsuarioId) -> int:
        return await self._contar(delete(SESIONES).where(SESIONES.c.usuario_id == usuario_id.valor))

    async def eliminar_vencidas(self, ahora: datetime, politica: PoliticaDeSesiones) -> int:
        """Las dos condiciones de `Sesion.esta_vigente`, en SQL: un test fija que coinciden."""
        vencidas = or_(
            SESIONES.c.expira_en <= ahora,
            SESIONES.c.ultimo_uso_en <= ahora - politica.inactividad_maxima,
        )
        return await self._contar(delete(SESIONES).where(vencidas))

    async def _contar(self, sentencia: Executable) -> int:
        """Filas que tocó la sentencia."""
        resultado = cast(CursorResult[Any], await self._sesion.execute(sentencia))
        return resultado.rowcount


def _membresia(fila: RowMapping) -> Membresia:
    return Membresia(UsuarioId(fila["usuario_id"]), LocalId(fila["local_id"]), Rol(fila["rol"]))


class MembresiasSQLAlchemy:
    def __init__(self, sesion: AsyncSession) -> None:
        self._sesion = sesion

    async def obtener_por_usuario(self, usuario_id: UsuarioId) -> Membresia | None:
        consulta = select(MEMBRESIAS).where(MEMBRESIAS.c.usuario_id == usuario_id.valor)
        fila = (await self._sesion.execute(consulta)).mappings().first()
        return None if fila is None else _membresia(fila)

    async def agregar(self, membresia: Membresia) -> None:
        await self._sesion.execute(
            insert(MEMBRESIAS).values(
                usuario_id=membresia.usuario_id.valor,
                local_id=membresia.local_id.valor,
                rol=membresia.rol.value,
            )
        )
