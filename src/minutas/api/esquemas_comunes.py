"""Valores que comparten la tienda y el panel: la hora del local y las franjas."""

from datetime import time
from enum import StrEnum
from typing import Annotated

from pydantic import BaseModel, PlainSerializer

from minutas.locales.dominio.dia_de_la_semana import DiaDeLaSemana
from minutas.locales.dominio.franja_horaria import FranjaHoraria

Hora = Annotated[time, PlainSerializer(lambda hora: hora.strftime("%H:%M"), return_type=str)]


class DiaHttp(StrEnum):
    """El día como código de texto: un número obligaría al cliente a conocer la numeración."""

    LUNES = "lunes"
    MARTES = "martes"
    MIERCOLES = "miercoles"
    JUEVES = "jueves"
    VIERNES = "viernes"
    SABADO = "sabado"
    DOMINGO = "domingo"

    @classmethod
    def desde_dominio(cls, dia: DiaDeLaSemana) -> "DiaHttp":
        return cls[dia.name]

    def a_dominio(self) -> DiaDeLaSemana:
        return DiaDeLaSemana[self.name]


class FranjaHttp(BaseModel):
    dia: DiaHttp
    apertura: Hora
    cierre: Hora

    @classmethod
    def desde_dominio(cls, franja: FranjaHoraria) -> "FranjaHttp":
        return cls(
            dia=DiaHttp.desde_dominio(franja.dia), apertura=franja.apertura, cierre=franja.cierre
        )
