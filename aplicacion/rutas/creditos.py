from flask import Blueprint, jsonify, request

from aplicacion.errores import ErrorAplicacion
from aplicacion.servicios.simulacion import ErrorSimulacion, simular_credito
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
