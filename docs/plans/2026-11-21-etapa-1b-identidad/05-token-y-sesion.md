# Tarea 5: Token, política de sesiones y sesión

**Archivos:**
- Crear: `src/minutas/identidad/dominio/sesion.py`
- Crear: `src/minutas/identidad/dominio/token.py`
- Test: `tests/unitarios/identidad/test_sesion.py`

---

## Decisiones de diseño

**`Token`:** el secreto de una cookie (la sesión o el del nonce). Nunca se guarda ni se registra: a la base va su SHA-256 y su `repr` lo oculta. El `repr` de la `Sesion` tampoco muestra el hash.

**`PoliticaDeSesiones` valida su invariante al construirse:** la inactividad tiene que ser positiva y no pasar la duración.

**`Sesion` decide su vigencia:**
- `Sesion.iniciar(usuario_id, token, ahora, politica)`: tope absoluto en `expira_en` (30 días); los 7 días sin uso se cuentan desde `ultimo_uso_en`. El user agent se recorta a 512 caracteres y uno vacío se guarda nulo.
- `asegurar_vigente(ahora, politica)` lanza `SesionRequerida`; `esta_vigente` es la misma regla como valor.
- `registrar_uso(ahora)` mueve el último uso como mucho una vez por hora.

**Desvío del diseño:** `asegurar_vigente` recibe la `PoliticaDeSesiones` además de `ahora`. La sesión guardada no lleva la inactividad máxima (no está en la tabla), y meterla en la entidad obligaría al repositorio a conocer la configuración. Efecto: un cambio de política rige también para las sesiones ya creadas.

---

## Paso 1: Escribir el test que falla

`tests/unitarios/identidad/test_sesion.py`:

```python
from datetime import UTC, datetime, timedelta

import pytest

from minutas.identidad.dominio.errores import SesionRequerida
from minutas.identidad.dominio.sesion import PoliticaDeSesiones, Sesion
from minutas.identidad.dominio.token import Token
from minutas.identidad.dominio.usuario_id import UsuarioId

INICIO = datetime(2026, 11, 13, 12, 0, tzinfo=UTC)
POLITICA = PoliticaDeSesiones(
    inactividad_maxima=timedelta(days=7), duracion_maxima=timedelta(days=30)
)
TOKEN = Token("token-fijo")


def iniciar(user_agent: str | None = None) -> Sesion:
    return Sesion.iniciar(UsuarioId.generar(), TOKEN, INICIO, POLITICA, "1.2.3.4", user_agent)


def test_iniciar_guarda_solo_el_hash_y_vence_a_los_30_dias() -> None:
    sesion = iniciar()

    assert sesion.hash_del_token == TOKEN.hash()
    assert "token-fijo" not in repr(sesion)
    assert TOKEN.hash() not in repr(sesion)
    assert sesion.expira_en == INICIO + timedelta(days=30)
    assert sesion.ultimo_uso_en == INICIO


def test_iniciar_recorta_el_user_agent_y_guarda_vacio_como_nulo() -> None:
    assert iniciar("x" * 1000).user_agent == "x" * 512
    assert iniciar("").user_agent is None


ANTES_DE_LA_INACTIVIDAD = (INICIO, INICIO + timedelta(days=7) - timedelta(seconds=1))
EN_LA_INACTIVIDAD = (INICIO, INICIO + timedelta(days=7))
ANTES_DEL_TOPE = (INICIO + timedelta(days=29), INICIO + timedelta(days=30) - timedelta(seconds=1))
EN_EL_TOPE = (INICIO + timedelta(days=29), INICIO + timedelta(days=30))


@pytest.mark.parametrize(("ultimo_uso", "ahora"), [ANTES_DE_LA_INACTIVIDAD, ANTES_DEL_TOPE])
def test_asegurar_vigente_antes_de_los_topes_no_falla(
    ultimo_uso: datetime, ahora: datetime
) -> None:
    iniciar().registrar_uso(ultimo_uso).asegurar_vigente(ahora, POLITICA)


@pytest.mark.parametrize(("ultimo_uso", "ahora"), [EN_LA_INACTIVIDAD, EN_EL_TOPE])
def test_asegurar_vigente_en_un_tope_falla(ultimo_uso: datetime, ahora: datetime) -> None:
    usada = iniciar().registrar_uso(ultimo_uso)

    assert not usada.esta_vigente(ahora, POLITICA)
    with pytest.raises(SesionRequerida):
        usada.asegurar_vigente(ahora, POLITICA)


def test_registrar_uso_mueve_el_ultimo_uso_solo_cada_una_hora() -> None:
    sesion = iniciar()

    assert sesion.registrar_uso(INICIO + timedelta(minutes=59)).ultimo_uso_en == INICIO
    hora = INICIO + timedelta(hours=1)
    assert sesion.registrar_uso(hora).ultimo_uso_en == hora


def test_hash_del_token_es_sha256_en_hexadecimal() -> None:
    esperado = "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
    assert Token("abc").hash() == esperado


def test_repr_del_token_no_muestra_el_valor() -> None:
    assert "secreto" not in repr(Token("secreto"))


def test_politica_con_la_inactividad_mayor_que_la_duracion_falla() -> None:
    with pytest.raises(ValueError, match="inactividad"):
        PoliticaDeSesiones(
            inactividad_maxima=timedelta(days=31), duracion_maxima=timedelta(days=30)
        )
```

## Paso 2: Correr el test y ver que falla

Run: `uv run pytest tests/unitarios/identidad/test_sesion.py -v`
Expected: FAIL con `ModuleNotFoundError: No module named 'minutas.identidad.dominio.sesion'`

## Paso 3: Implementación

`src/minutas/identidad/dominio/sesion.py`:

```python
"""Sesión del panel: el token viaja en la cookie y en la base queda solo su hash."""

from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from typing import Self

from minutas.compartido.dominio.identificador import Identificador
from minutas.identidad.dominio.errores import SesionRequerida
from minutas.identidad.dominio.token import Token
from minutas.identidad.dominio.usuario_id import UsuarioId

INTERVALO_DE_REGISTRO_DE_USO = timedelta(hours=1)
LARGO_MAXIMO_DE_USER_AGENT = 512


@dataclass(frozen=True, slots=True)
class SesionId(Identificador):
    """Identifica una sesión."""


@dataclass(frozen=True, slots=True)
class PoliticaDeSesiones:
    """Los plazos los arma la composición desde la configuración: el dominio no lee el entorno."""

    inactividad_maxima: timedelta
    duracion_maxima: timedelta

    def __post_init__(self) -> None:
        if not timedelta(0) < self.inactividad_maxima <= self.duracion_maxima:
            raise ValueError("La inactividad máxima tiene que ser positiva y no pasar la duración")


@dataclass(frozen=True, slots=True, kw_only=True)
class Sesion:
    id: SesionId
    usuario_id: UsuarioId
    # Nunca se registra: tampoco aparece en el `repr` de la sesión.
    hash_del_token: str = field(repr=False)
    creada_en: datetime
    ultimo_uso_en: datetime
    expira_en: datetime
    ip: str | None
    user_agent: str | None

    @classmethod
    def iniciar(
        cls,
        usuario_id: UsuarioId,
        token: Token,
        ahora: datetime,
        politica: PoliticaDeSesiones,
        ip: str | None = None,
        user_agent: str | None = None,
    ) -> Self:
        return cls(
            id=SesionId.generar(),
            usuario_id=usuario_id,
            hash_del_token=token.hash(),
            creada_en=ahora,
            ultimo_uso_en=ahora,
            expira_en=ahora + politica.duracion_maxima,
            ip=ip,
            user_agent=user_agent[:LARGO_MAXIMO_DE_USER_AGENT] if user_agent else None,
        )

    def esta_vigente(self, ahora: datetime, politica: PoliticaDeSesiones) -> bool:
        """Vence en el tope absoluto o tras los días sin uso, lo que llegue primero."""
        return ahora < self.expira_en and ahora - self.ultimo_uso_en < politica.inactividad_maxima

    def asegurar_vigente(self, ahora: datetime, politica: PoliticaDeSesiones) -> None:
        if not self.esta_vigente(ahora, politica):
            raise SesionRequerida("Tu sesión venció: volvé a iniciar sesión")

    def registrar_uso(self, ahora: datetime) -> "Sesion":
        """Mueve el último uso como mucho una vez por hora: casi ninguna solicitud escribe."""
        toca = ahora - self.ultimo_uso_en >= INTERVALO_DE_REGISTRO_DE_USO
        return replace(self, ultimo_uso_en=ahora if toca else self.ultimo_uso_en)
```

`src/minutas/identidad/dominio/token.py`:

```python
"""Un secreto que viaja solo en una cookie: la sesión o el del nonce del login."""

import hashlib
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Token:
    """Nunca se guarda ni se registra: a la base va su hash, y su `repr` lo oculta."""

    valor: str

    def hash(self) -> str:
        """SHA-256 en hexadecimal."""
        return hashlib.sha256(self.valor.encode()).hexdigest()

    def __repr__(self) -> str:
        return "Token(***)"
```

## Paso 4: Correr los tests y ver que pasan

Run: `uv run pytest tests/unitarios/identidad/test_sesion.py -v && uv run ruff check && uv run ruff format --check && uv run mypy && uv run pytest`
Expected: PASS, ruff y mypy limpios, y la suite completa en `346 passed`

## Paso 5: Commit

```bash
git add src/minutas/identidad/dominio/sesion.py src/minutas/identidad/dominio/token.py tests/unitarios/identidad/test_sesion.py
git commit -m "feat(identidad): token, política de sesiones y sesión con sus vencimientos" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```
