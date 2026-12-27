from flask import Blueprint, current_app, g, jsonify
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from aplicacion.errores import ErrorAplicacion
from aplicacion.extensiones import base_datos

diagnostico = Blueprint("diagnostico", __name__)


@diagnostico.get("/salud")
def consultar_salud():
    return jsonify(estado="activo")


@diagnostico.get("/disponibilidad")
def consultar_disponibilidad():
    try:
        base_datos.session.execute(text("SELECT 1")).scalar_one()
    except SQLAlchemyError as error:
        current_app.logger.warning(
            "base_datos_no_disponible",
            extra={"tipo_error": type(error).__name__, "id_solicitud": g.id_solicitud},
        )
        raise ErrorAplicacion("Database unavailable.", "BASE_DATOS_NO_DISPONIBLE", 503) from error
    return jsonify(estado="disponible", base_datos="conectada")
