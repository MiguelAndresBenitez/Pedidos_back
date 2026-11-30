import asyncio
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from minutas.compartido.dominio.local_id import LocalId
from minutas.identidad.dominio.email import Email
from minutas.identidad.dominio.errores import AdminYaInvitado
from minutas.identidad.dominio.identidad_verificada import IdentidadVerificada
from minutas.identidad.dominio.membresia import Membresia
from minutas.identidad.dominio.sesion import PoliticaDeSesiones, Sesion
from minutas.identidad.dominio.token import Token
from minutas.identidad.dominio.usuario import (
    UsuarioSinVincular,
    UsuarioVinculado,
    invitar_usuario,
)
from minutas.identidad.dominio.usuario_id import UsuarioId
from minutas.identidad.infraestructura.unidades_de_trabajo_sqlalchemy import (
    UnidadDeIdentidadSQLAlchemy,
    UnidadDelAltaDeAdminSQLAlchemy,
)
from soporte.locales_en_base import insertar_local

pytestmark = pytest.mark.integracion

type Fabrica = async_sessionmaker[AsyncSession]

AHORA = datetime(2026, 11, 13, 12, 0, tzinfo=UTC)
POLITICA = PoliticaDeSesiones(
    inactividad_maxima=timedelta(days=7), duracion_maxima=timedelta(days=30)
)
ANA = Email("ana@ejemplo.com")


async def invitar(fabrica: Fabrica, local_id: LocalId, email: Email) -> UsuarioSinVincular:
    usuario = invitar_usuario(email)
    async with UnidadDelAltaDeAdminSQLAlchemy(fabrica, local_id) as unidad:
        await unidad.usuarios.agregar(usuario)
        await unidad.membresias.agregar(Membresia(usuario.id, local_id))
        await unidad.confirmar()
    return usuario


async def vincular(fabrica: Fabrica, usuario: UsuarioSinVincular, sub: str) -> UsuarioVinculado:
    vinculado = usuario.ingresar_con(IdentidadVerificada(sub, usuario.email))
    async with UnidadDeIdentidadSQLAlchemy(fabrica) as unidad:
        await unidad.usuarios.guardar(vinculado)
        await unidad.confirmar()
    return vinculado


async def test_obtener_por_identidad_prioriza_el_sub_sobre_un_pendiente(
    fabrica_de_sesiones: Fabrica,
) -> None:
    local_id = await insertar_local(fabrica_de_sesiones, "local-a")
    ana = await vincular(
        fabrica_de_sesiones, await invitar(fabrica_de_sesiones, local_id, ANA), "s1"
    )
    beto = Email("beto@ejemplo.com")
    otro_local = await insertar_local(fabrica_de_sesiones, "local-b")
    await invitar(fabrica_de_sesiones, otro_local, beto)

    async with UnidadDeIdentidadSQLAlchemy(fabrica_de_sesiones) as unidad:
        encontrado = await unidad.usuarios.obtener_por_identidad(IdentidadVerificada("s1", beto))

    assert encontrado == ana


async def test_obtener_por_identidad_no_busca_vinculados_por_email(
    fabrica_de_sesiones: Fabrica,
) -> None:
    local_id = await insertar_local(fabrica_de_sesiones, "local-a")
    await vincular(fabrica_de_sesiones, await invitar(fabrica_de_sesiones, local_id, ANA), "s1")

    async with UnidadDeIdentidadSQLAlchemy(fabrica_de_sesiones) as unidad:
        encontrado = await unidad.usuarios.obtener_por_identidad(IdentidadVerificada("s2", ANA))

    assert encontrado is None


async def test_invitar_dos_veces_el_mismo_email_pendiente_falla_sin_dejar_nada(
    fabrica_de_sesiones: Fabrica,
) -> None:
    local_a = await insertar_local(fabrica_de_sesiones, "local-a")
    local_b = await insertar_local(fabrica_de_sesiones, "local-b")
    await invitar(fabrica_de_sesiones, local_a, ANA)

    with pytest.raises(AdminYaInvitado):
        await invitar(fabrica_de_sesiones, local_b, ANA)

    async with UnidadDeIdentidadSQLAlchemy(fabrica_de_sesiones) as unidad:
        assert len(await unidad.usuarios.listar_por_email(ANA)) == 1


async def test_el_alta_es_atomica_si_falla_la_membresia_no_queda_el_usuario(
    fabrica_de_sesiones: Fabrica,
) -> None:
    propio = await insertar_local(fabrica_de_sesiones, "local-a")
    ajeno = await insertar_local(fabrica_de_sesiones, "local-b")
    usuario = invitar_usuario(ANA)

    with pytest.raises(Exception, match="row-level security"):
        async with UnidadDelAltaDeAdminSQLAlchemy(fabrica_de_sesiones, propio) as unidad:
            await unidad.usuarios.agregar(usuario)
            await unidad.membresias.agregar(Membresia(usuario.id, ajeno))
            await unidad.confirmar()

    async with UnidadDeIdentidadSQLAlchemy(fabrica_de_sesiones) as unidad:
        assert await unidad.usuarios.obtener_por_id(usuario.id) is None


async def test_el_ultimo_uso_no_se_pisa_con_dos_solicitudes_a_la_vez(
    fabrica_de_sesiones: Fabrica,
) -> None:
    local_id = await insertar_local(fabrica_de_sesiones, "local-a")
    ana = await invitar(fabrica_de_sesiones, local_id, ANA)
    token = Token("token-de-ana")
    sesion = Sesion.iniciar(ana.id, token, AHORA, POLITICA, "1.2.3.4", "Firefox")
    async with UnidadDeIdentidadSQLAlchemy(fabrica_de_sesiones) as unidad:
        await unidad.sesiones.agregar(sesion)
        await unidad.confirmar()

    async def usar(cuando: datetime) -> bool:
        async with UnidadDeIdentidadSQLAlchemy(fabrica_de_sesiones) as unidad:
            escribio = await unidad.sesiones.guardar_uso(sesion.registrar_uso(cuando))
            await unidad.confirmar()
        return escribio

    una_hora = AHORA + timedelta(hours=1)
    escrituras = await asyncio.gather(usar(una_hora + timedelta(minutes=5)), usar(una_hora))

    assert sorted(escrituras) == [False, True]

    async with UnidadDeIdentidadSQLAlchemy(fabrica_de_sesiones) as unidad:
        leida = await unidad.sesiones.buscar_por_hash(token.hash())
    assert leida is not None
    assert leida.ultimo_uso_en in {una_hora, una_hora + timedelta(minutes=5)}
    assert leida.ip == "1.2.3.4"


async def test_eliminar_vencidas_y_de_usuario_devuelven_cuantas_borraron(
    fabrica_de_sesiones: Fabrica,
) -> None:
    local_id = await insertar_local(fabrica_de_sesiones, "local-a")
    ana = await invitar(fabrica_de_sesiones, local_id, ANA)
    async with UnidadDeIdentidadSQLAlchemy(fabrica_de_sesiones) as unidad:
        for dias, valor in ((8, "vieja"), (1, "nueva-1"), (0, "nueva-2")):
            cuando = AHORA - timedelta(days=dias)
            await unidad.sesiones.agregar(Sesion.iniciar(ana.id, Token(valor), cuando, POLITICA))
        assert await unidad.sesiones.eliminar_vencidas(AHORA, POLITICA) == 1
        assert await unidad.sesiones.eliminar_de_usuario(ana.id) == 2
        assert await unidad.sesiones.eliminar_de_usuario(UsuarioId.generar()) == 0
        await unidad.confirmar()


@pytest.mark.parametrize(
    ("creada", "usada", "ahora"),
    [
        (AHORA, AHORA, AHORA + timedelta(days=7) - timedelta(seconds=1)),
        (AHORA, AHORA, AHORA + timedelta(days=7)),
        (AHORA, AHORA + timedelta(days=29), AHORA + timedelta(days=30) - timedelta(seconds=1)),
        (AHORA, AHORA + timedelta(days=29), AHORA + timedelta(days=30)),
    ],
    ids=["antes de la inactividad", "en la inactividad", "antes del tope", "en el tope"],
)
async def test_eliminar_vencidas_coincide_con_la_vigencia_del_dominio(
    fabrica_de_sesiones: Fabrica, creada: datetime, usada: datetime, ahora: datetime
) -> None:
    local_id = await insertar_local(fabrica_de_sesiones, "local-a")
    ana = await invitar(fabrica_de_sesiones, local_id, ANA)
    sesion = Sesion.iniciar(ana.id, Token("t"), creada, POLITICA).registrar_uso(usada)
    async with UnidadDeIdentidadSQLAlchemy(fabrica_de_sesiones) as unidad:
        await unidad.sesiones.agregar(sesion)
        borradas = await unidad.sesiones.eliminar_vencidas(ahora, POLITICA)

    assert borradas == (0 if sesion.esta_vigente(ahora, POLITICA) else 1)
