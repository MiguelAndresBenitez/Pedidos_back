import pytest

from minutas.compartido.dominio.local_id import LocalId
from minutas.identidad.dominio.email import Email
from minutas.identidad.dominio.errores import UsuarioNoHabilitado
from minutas.identidad.dominio.identidad_verificada import IdentidadVerificada
from minutas.identidad.dominio.membresia import Membresia, Rol, habilitar
from minutas.identidad.dominio.usuario import UsuarioVinculado, invitar_usuario
from minutas.identidad.dominio.usuario_id import UsuarioId

ANA = Email("ana@ejemplo.com")


def test_ingresar_con_el_mismo_email_vincula_el_sub() -> None:
    pendiente = invitar_usuario(ANA)

    vinculado = pendiente.ingresar_con(IdentidadVerificada("sub-1", ANA))

    assert vinculado == UsuarioVinculado(id=pendiente.id, email=ANA, sub="sub-1")


def test_ingresar_con_otro_email_estando_pendiente_no_esta_habilitado() -> None:
    with pytest.raises(UsuarioNoHabilitado):
        invitar_usuario(ANA).ingresar_con(IdentidadVerificada("sub-1", Email("beto@ej.com")))


def test_ingresar_vinculado_con_el_mismo_sub_actualiza_el_email() -> None:
    vinculado = invitar_usuario(ANA).ingresar_con(IdentidadVerificada("sub-1", ANA))
    nuevo = Email("ana.garcia@ejemplo.com")

    assert vinculado.ingresar_con(IdentidadVerificada("sub-1", nuevo)).email == nuevo


def test_ingresar_vinculado_con_otro_sub_no_esta_habilitado() -> None:
    vinculado = invitar_usuario(ANA).ingresar_con(IdentidadVerificada("sub-1", ANA))

    with pytest.raises(UsuarioNoHabilitado):
        vinculado.ingresar_con(IdentidadVerificada("sub-2", ANA))


def test_habilitar_una_membresia_de_admin_la_devuelve() -> None:
    membresia = Membresia(UsuarioId.generar(), LocalId.generar())

    assert membresia.rol == Rol.ADMIN
    assert habilitar(membresia) == membresia


def test_habilitar_sin_membresia_no_esta_habilitado() -> None:
    with pytest.raises(UsuarioNoHabilitado):
        habilitar(None)


def test_usuario_no_habilitado_no_dice_por_que() -> None:
    assert UsuarioNoHabilitado().mensaje == "Tu cuenta no está habilitada para entrar"
