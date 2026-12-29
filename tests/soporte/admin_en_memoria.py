"""Un local con su admin invitado en los dobles en memoria, listo para iniciar sesión."""

from minutas.composicion import crear_casos_de_uso
from minutas.identidad.dominio.email import Email
from minutas.locales.dominio.modalidad import Modalidad
from minutas.locales.dominio.slug import Slug
from minutas.locales.dominio.whatsapp import Whatsapp
from soporte.servicios_en_memoria import ServiciosEnMemoria

SLUG = "la-esquina"
EMAIL = "ana@ejemplo.com"
CREDENCIAL_DE_ANA = "credencial-de-ana"


async def dar_de_alta_local_y_admin(memoria: ServiciosEnMemoria) -> None:
    casos = crear_casos_de_uso(memoria.servicios)
    await casos.dar_de_alta_local.ejecutar(
        Slug(SLUG), "La Esquina", Whatsapp("5493515123456"), frozenset(Modalidad)
    )
    await casos.dar_de_alta_admin.ejecutar(SLUG, Email(EMAIL))
    memoria.verificador.registrar(CREDENCIAL_DE_ANA, "sub-de-ana", EMAIL)
