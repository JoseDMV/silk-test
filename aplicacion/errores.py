from http import HTTPStatus

from flask import Flask, g, jsonify
from werkzeug.exceptions import HTTPException

from aplicacion.extensiones import base_datos


class ErrorAplicacion(Exception):
    def __init__(self, mensaje: str, codigo: str, estado_http: int = 400):
        super().__init__(mensaje)
        self.mensaje = mensaje
        self.codigo = codigo
        self.estado_http = estado_http


def contenido_error(codigo: str, mensaje: str) -> dict:
    return {
        "error": {
            "codigo": codigo,
            "mensaje": mensaje,
            "id_solicitud": g.id_solicitud,
        }
    }


def registrar_errores(aplicacion: Flask) -> None:
    @aplicacion.errorhandler(ErrorAplicacion)
    def manejar_error_aplicacion(error: ErrorAplicacion):
        base_datos.session.rollback()
        return jsonify(contenido_error(error.codigo, error.mensaje)), error.estado_http

    @aplicacion.errorhandler(HTTPException)
    def manejar_error_http(error: HTTPException):
        base_datos.session.rollback()
        respuesta = error.get_response()
        estado = HTTPStatus(respuesta.status_code)
        respuesta.data = aplicacion.json.dumps(contenido_error(estado.name, estado.phrase))
        respuesta.content_type = "application/json"
        return respuesta

    @aplicacion.errorhandler(Exception)
    def manejar_error_inesperado(error: Exception):
        base_datos.session.rollback()
        aplicacion.logger.error(
            "error_inesperado",
            extra={"tipo_error": type(error).__name__, "id_solicitud": g.id_solicitud},
        )
        return jsonify(contenido_error("ERROR_INTERNO", "Internal server error.")), 500
