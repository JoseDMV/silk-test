from flask import Blueprint, current_app, jsonify, request
from sqlalchemy.exc import OperationalError

from aplicacion.errores import ErrorAplicacion
from aplicacion.extensiones import base_datos
from aplicacion.fechas import fecha_negocio
from aplicacion.servicios.creditos import crear_credito
from aplicacion.servicios.errores import ErrorOperacion
from aplicacion.servicios.simulacion import ErrorSimulacion, simular_credito
from aplicacion.validaciones.creditos import validar_creacion
from aplicacion.validaciones.simulacion import validar_simulacion

creditos = Blueprint("creditos", __name__)


@creditos.post("/loans/simulate")
def simular():
    datos = validar_simulacion(request.get_json())
    try:
        resultado = simular_credito(datos)
    except ErrorSimulacion as error:
        raise ErrorAplicacion(str(error), "SIMULACION_INVALIDA", 422) from error
    return jsonify(resultado)


@creditos.post("/loans")
def crear():
    solicitud = validar_creacion(request.get_json(), fecha_negocio())
    try:
        resultado = crear_credito(
            base_datos.session, solicitud, current_app.config["LIMITE_ENDEUDAMIENTO"]
        )
    except ErrorOperacion as error:
        raise ErrorAplicacion(str(error), error.codigo, error.estado_http) from error
    except OperationalError as error:
        raise ErrorAplicacion("Database unavailable.", "BASE_DATOS_NO_DISPONIBLE", 503) from error
    return jsonify(resultado), 201
