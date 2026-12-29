# Tarea 4: Email, usuario pendiente o vinculado, rol y membresía

**Archivos:**
- Crear: `src/minutas/identidad/dominio/email.py`
- Crear: `src/minutas/identidad/dominio/errores.py`
- Crear: `src/minutas/identidad/dominio/identidad_verificada.py`
- Crear: `src/minutas/identidad/dominio/membresia.py`
- Crear: `src/minutas/identidad/dominio/usuario.py`
- Crear: `src/minutas/identidad/dominio/usuario_id.py`
- Test: `tests/unitarios/identidad/test_email.py`
- Test: `tests/unitarios/identidad/test_usuario.py`

---

## Decisiones de diseño

**¿Cómo se modela el usuario?**
- Dos variantes inmutables que responden a `ingresar_con(identidad)` (polimorfismo, sin `if` por estado):
  - `UsuarioSinVincular` (pendiente): invitado por el owner, se lo reconoce por el email. Si coincide, pasa a `UsuarioVinculado` guardando el `sub`.
  - `UsuarioVinculado`: se lo reconoce por el `sub`; si el email cambió en Google, se actualiza.
- Cualquier otra combinación es `UsuarioNoHabilitado` (403), siempre con el mismo mensaje: no se puede averiguar quién está dado de alta.
- El `sub` es el identificador permanente; el email puede cambiar o pasar a otra persona, así que solo identifica a un pendiente (el índice de la tarea 8 lo hace único solo entre pendientes).

**Quién entra al panel, en un solo lugar:** `habilitar(membresia)` exige una membresía con un rol que administre (`Rol.asegurar_puede_administrar()`). La usan el login y cada solicitud del panel; si se suma un rol o una baja, cambia acá. Locales no conoce roles.

**Errores nuevos:** `token_invalido` y `sesion_requerida` (401), `usuario_no_habilitado` (403), `email_invalido` (422), `admin_ya_invitado` y `email_repetido` (409), `usuario_no_encontrado` (404, consola) y `servicio_de_google_no_disponible` (503).

---

## Paso 1: Escribir el test que falla

`tests/unitarios/identidad/test_email.py`:

```python
import pytest

from minutas.identidad.dominio.email import Email
from minutas.identidad.dominio.errores import EmailInvalido


def test_desde_texto_normaliza_mayusculas_y_espacios() -> None:
    assert Email.desde_texto("  Ana@Ejemplo.COM ") == Email("ana@ejemplo.com")


@pytest.mark.parametrize("texto", ["", "ana", "ana@", "ana@ejemplo", "a b@ejemplo.com"])
def test_desde_texto_rechaza_lo_que_no_es_un_email(texto: str) -> None:
    with pytest.raises(EmailInvalido):
        Email.desde_texto(texto)


def test_crear_con_mayusculas_falla() -> None:
    with pytest.raises(EmailInvalido):
        Email("Ana@ejemplo.com")
```

`tests/unitarios/identidad/test_usuario.py`:

```python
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
```

## Paso 2: Correr el test y ver que falla

Run: `uv run pytest tests/unitarios/identidad/test_email.py tests/unitarios/identidad/test_usuario.py -v`
Expected: FAIL con `ModuleNotFoundError: No module named 'minutas.identidad.dominio.email'`

## Paso 3: Implementación

`src/minutas/identidad/dominio/email.py`:

```python
"""Email de un usuario: siempre en minúsculas, así se compara sin sorpresas."""

import re
from dataclasses import dataclass
from typing import Self

from minutas.identidad.dominio.errores import EmailInvalido

PATRON_DE_EMAIL = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")
LARGO_MAXIMO_DE_EMAIL = 254


@dataclass(frozen=True, slots=True)
class Email:
    valor: str

    def __post_init__(self) -> None:
        if (
            not PATRON_DE_EMAIL.fullmatch(self.valor)
            or self.valor != self.valor.lower()
            or len(self.valor) > LARGO_MAXIMO_DE_EMAIL
        ):
            raise EmailInvalido(f"'{self.valor}' no es un email válido")

    @classmethod
    def desde_texto(cls, texto: str) -> Self:
        """Acepta mayúsculas y espacios alrededor, como lo escribe una persona."""
        return cls(texto.strip().lower())

    def __str__(self) -> str:
        return self.valor
```

`src/minutas/identidad/dominio/errores.py`:

```python
"""Errores del contexto Identidad."""

from minutas.compartido.dominio.errores import (
    AccesoDenegado,
    Conflicto,
    NoAutenticado,
    NoEncontrado,
    ReglaDeNegocioIncumplida,
    ServicioNoDisponible,
)


class TokenInvalido(NoAutenticado):
    codigo = "token_invalido"


class SesionRequerida(NoAutenticado):
    codigo = "sesion_requerida"

    def __init__(self, mensaje: str = "Iniciá sesión para continuar") -> None:
        super().__init__(mensaje)


class UsuarioNoHabilitado(AccesoDenegado):
    """Siempre el mismo mensaje: no se puede averiguar quién está dado de alta."""

    codigo = "usuario_no_habilitado"

    def __init__(self) -> None:
        super().__init__("Tu cuenta no está habilitada para entrar")


class EmailInvalido(ReglaDeNegocioIncumplida):
    codigo = "email_invalido"


class AdminYaInvitado(Conflicto):
    codigo = "admin_ya_invitado"


class UsuarioNoEncontrado(NoEncontrado):
    codigo = "usuario_no_encontrado"


class EmailRepetido(Conflicto):
    """Varios usuarios vinculados comparten el email: la consola pide el id."""

    codigo = "email_repetido"


class ServicioDeGoogleNoDisponible(ServicioNoDisponible):
    codigo = "servicio_de_google_no_disponible"
```

`src/minutas/identidad/dominio/identidad_verificada.py`:

```python
"""Lo que el proveedor de identidad garantiza de quien inicia sesión."""

from dataclasses import dataclass

from minutas.identidad.dominio.email import Email


@dataclass(frozen=True, slots=True)
class IdentidadVerificada:
    """`sub` es el id estable de la cuenta de Google; el email puede cambiar."""

    sub: str
    email: Email
```

`src/minutas/identidad/dominio/membresia.py`:

```python
"""Membresía: qué usuario administra qué local y con qué rol."""

from dataclasses import dataclass
from enum import StrEnum

from minutas.compartido.dominio.local_id import LocalId
from minutas.identidad.dominio.errores import UsuarioNoHabilitado
from minutas.identidad.dominio.usuario_id import UsuarioId


class Rol(StrEnum):
    ADMIN = "admin"

    def asegurar_puede_administrar(self) -> None:
        """Locales no conoce roles: Identidad decide quién entra al panel."""
        if self not in ROLES_QUE_ADMINISTRAN:
            raise UsuarioNoHabilitado()


ROLES_QUE_ADMINISTRAN = frozenset({Rol.ADMIN})


@dataclass(frozen=True, slots=True)
class Membresia:
    usuario_id: UsuarioId
    local_id: LocalId
    rol: Rol = Rol.ADMIN


def habilitar(membresia: Membresia | None) -> Membresia:
    """La única regla de quién entra al panel: tener una membresía con un rol que administre.

    La usan el login y cada solicitud del panel; si se suma un rol o una baja, cambia acá.
    """
    if membresia is None:
        raise UsuarioNoHabilitado()
    membresia.rol.asegurar_puede_administrar()
    return membresia
```

`src/minutas/identidad/dominio/usuario.py`:

```python
"""Usuario de la plataforma: pendiente hasta su primer login, después vinculado a Google.

El `sub` es el identificador permanente de la cuenta de Google; el email puede cambiar o
pasar a otra persona, así que solo identifica a un usuario mientras está pendiente.
"""

from dataclasses import dataclass, replace

from minutas.identidad.dominio.email import Email
from minutas.identidad.dominio.errores import UsuarioNoHabilitado
from minutas.identidad.dominio.identidad_verificada import IdentidadVerificada
from minutas.identidad.dominio.usuario_id import UsuarioId


@dataclass(frozen=True, slots=True, kw_only=True)
class UsuarioSinVincular:
    """Invitado por el owner, todavía no entró: se lo reconoce por el email."""

    id: UsuarioId
    email: Email

    def ingresar_con(self, identidad: IdentidadVerificada) -> "UsuarioVinculado":
        """El primer login guarda el `sub`: desde ahí, la cuenta queda vinculada."""
        if identidad.email != self.email:
            raise UsuarioNoHabilitado()
        return UsuarioVinculado(id=self.id, email=identidad.email, sub=identidad.sub)


@dataclass(frozen=True, slots=True, kw_only=True)
class UsuarioVinculado:
    """Ya entró con Google: se lo reconoce por el `sub`, aunque cambie el email."""

    id: UsuarioId
    email: Email
    sub: str

    def ingresar_con(self, identidad: IdentidadVerificada) -> "UsuarioVinculado":
        """Si el email cambió en Google, se actualiza: entre vinculados no es único."""
        if identidad.sub != self.sub:
            raise UsuarioNoHabilitado()
        return replace(self, email=identidad.email)


type Usuario = UsuarioSinVincular | UsuarioVinculado


def invitar_usuario(email: Email) -> UsuarioSinVincular:
    return UsuarioSinVincular(id=UsuarioId.generar(), email=email)
```

`src/minutas/identidad/dominio/usuario_id.py`:

```python
"""Identificador del usuario."""

from dataclasses import dataclass

from minutas.compartido.dominio.identificador import Identificador


@dataclass(frozen=True, slots=True)
class UsuarioId(Identificador):
    """Identifica a un usuario de la plataforma."""
```

## Paso 4: Correr los tests y ver que pasan

Run: `uv run pytest tests/unitarios/identidad/test_email.py tests/unitarios/identidad/test_usuario.py -v && uv run ruff check && uv run ruff format --check && uv run mypy && uv run pytest`
Expected: PASS, ruff y mypy limpios, y la suite completa en `336 passed`

## Paso 5: Commit

```bash
git add src/minutas/identidad/dominio/email.py src/minutas/identidad/dominio/errores.py src/minutas/identidad/dominio/identidad_verificada.py src/minutas/identidad/dominio/membresia.py src/minutas/identidad/dominio/usuario.py src/minutas/identidad/dominio/usuario_id.py tests/unitarios/identidad/test_email.py tests/unitarios/identidad/test_usuario.py
git commit -m "feat(identidad): email, usuario pendiente o vinculado, rol y membresía" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```
