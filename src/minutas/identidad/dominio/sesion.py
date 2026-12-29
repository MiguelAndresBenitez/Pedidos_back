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
