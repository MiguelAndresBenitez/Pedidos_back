"""Lee el archivo de un formulario multipart desde el stream, cortando al pasar el límite.

La ruta no declara `UploadFile` ni `Form`: FastAPI leería y guardaría todo el cuerpo antes de
resolver la sesión. Así, primero se valida la sesión y después se lee, contando los bytes.
"""

from fastapi import Request
from python_multipart.exceptions import MultipartParseError
from python_multipart.multipart import MultipartParser, parse_options_header

from minutas.locales.dominio.errores import ImagenDemasiadoGrande, ImagenInvalida

DETALLE_DEMASIADO_GRANDE = "La imagen supera los 2 MB"
# Lo que ocupan los encabezados del formulario alrededor del archivo.
MARGEN_DEL_FORMULARIO = 16 * 1024
# Tope de cada encabezado de parte (nombre o valor): ninguno legítimo se acerca.
LARGO_MAXIMO_DE_ENCABEZADO = 1024


class ArchivoDelFormulario:
    """Callbacks del parser: junta las partes del campo pedido y cuenta los bytes."""

    def __init__(self, campo: str, tamanio_maximo: int) -> None:
        self._campo = campo.encode()
        self._tamanio_maximo = tamanio_maximo
        self._partes: list[bytes] = []
        self._tamanio = 0
        self._encabezado = b""
        self._valor = b""
        self._encabezados: dict[bytes, bytes] = {}
        self._es_el_campo = False
        self.encontrado = False

    def contenido(self) -> bytes:
        return b"".join(self._partes)

    def al_empezar_parte(self) -> None:
        self._encabezados = {}

    def al_leer_nombre_de_encabezado(self, datos: bytes, inicio: int, fin: int) -> None:
        self._encabezado = acotar(self._encabezado + datos[inicio:fin])

    def al_leer_valor_de_encabezado(self, datos: bytes, inicio: int, fin: int) -> None:
        self._valor = acotar(self._valor + datos[inicio:fin])

    def al_terminar_encabezado(self) -> None:
        self._encabezados[self._encabezado.lower()] = self._valor
        self._encabezado, self._valor = b"", b""

    def al_terminar_encabezados(self) -> None:
        _, opciones = parse_options_header(self._encabezados.get(b"content-disposition", b""))
        self._es_el_campo = opciones.get(b"name") == self._campo
        self.encontrado = self.encontrado or self._es_el_campo

    def al_leer_datos(self, datos: bytes, inicio: int, fin: int) -> None:
        if not self._es_el_campo:
            return
        self._tamanio += fin - inicio
        if self._tamanio > self._tamanio_maximo:
            raise ImagenDemasiadoGrande(DETALLE_DEMASIADO_GRANDE)
        self._partes.append(datos[inicio:fin])


def acotar(encabezado: bytes) -> bytes:
    if len(encabezado) > LARGO_MAXIMO_DE_ENCABEZADO:
        raise ImagenInvalida("El formulario de la imagen trae un encabezado demasiado largo")
    return encabezado


async def leer_archivo_del_formulario(request: Request, campo: str, tamanio_maximo: int) -> bytes:
    """Lanza `ImagenDemasiadoGrande` (422) al pasar el límite, sin leer el resto, e
    `ImagenInvalida` (422) si el cuerpo no es un formulario con ese campo.

    Cuenta dos cosas: el campo pedido (hasta el tamaño máximo) y el cuerpo entero (hasta el
    máximo más el margen), así otra parte del formulario tampoco se lee sin tope.
    """
    tope_del_cuerpo = tamanio_maximo + MARGEN_DEL_FORMULARIO
    declarado = request.headers.get("content-length", "")
    if declarado.isdigit() and int(declarado) > tope_del_cuerpo:
        raise ImagenDemasiadoGrande(DETALLE_DEMASIADO_GRANDE)
    tipo, opciones = parse_options_header(request.headers.get("content-type", ""))
    limite = opciones.get(b"boundary")
    if tipo != b"multipart/form-data" or not limite:
        raise ImagenInvalida("Mandá la imagen como multipart/form-data")
    archivo = ArchivoDelFormulario(campo, tamanio_maximo)
    parser = MultipartParser(
        limite,
        {
            "on_part_begin": archivo.al_empezar_parte,
            "on_header_field": archivo.al_leer_nombre_de_encabezado,
            "on_header_value": archivo.al_leer_valor_de_encabezado,
            "on_header_end": archivo.al_terminar_encabezado,
            "on_headers_finished": archivo.al_terminar_encabezados,
            "on_part_data": archivo.al_leer_datos,
        },
    )
    recibido = 0
    try:
        async for parte in request.stream():
            recibido += len(parte)
            if recibido > tope_del_cuerpo:
                raise ImagenDemasiadoGrande(DETALLE_DEMASIADO_GRANDE)
            parser.write(parte)
        parser.finalize()
    except MultipartParseError as error:
        raise ImagenInvalida("El formulario de la imagen está mal armado") from error
    if not archivo.encontrado:
        raise ImagenInvalida(f"Falta el campo '{campo}' con la imagen")
    return archivo.contenido()
