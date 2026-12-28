from flask import Blueprint, current_app, jsonify, request
from sqlalchemy.exc import IntegrityError, OperationalError

from aplicacion.errores import ErrorAplicacion
from aplicacion.extensiones import base_datos
from aplicacion.fechas import fecha_negocio
from aplicacion.servicios.creditos import crear_credito
from aplicacion.servicios.errores import ErrorOperacion
from aplicacion.servicios.extractos import generar_extracto
from aplicacion.servicios.pagos import registrar_pago
from aplicacion.servicios.simulacion import ErrorSimulacion, simular_credito
from aplicacion.validaciones.creditos import validar_creacion
from aplicacion.validaciones.extractos import validar_corte
from aplicacion.validaciones.pagos import validar_pago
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


@creditos.post("/loans/<uuid:loan_id>/payments")
def registrar(loan_id):
    fecha = fecha_negocio()
    solicitud = validar_pago(request.get_json(), fecha)
    try:
        resultado, repetido = registrar_pago(base_datos.session, loan_id, solicitud, fecha)
    except ErrorOperacion as error:
        raise ErrorAplicacion(str(error), error.codigo, error.estado_http) from error
    except OperationalError as error:
        raise ErrorAplicacion("Database unavailable.", "BASE_DATOS_NO_DISPONIBLE", 503) from error
    except IntegrityError as error:
        if getattr(error.orig.diag, "constraint_name", None) == "pago_referencia_unica":
            raise ErrorAplicacion(
                "Payment reference already exists.", "REFERENCIA_EN_CONFLICTO", 409
            ) from error
        raise
    respuesta = jsonify(resultado)
    respuesta.headers["X-Pago-Repetido"] = "true" if repetido else "false"
    return respuesta, 200 if repetido else 201


@creditos.get("/loans/<uuid:loan_id>/statement")
def consultar_extracto(loan_id):
    fecha_actual = fecha_negocio()
    fecha_corte = validar_corte(request.args, fecha_actual)
    try:
        resultado = generar_extracto(base_datos.session, loan_id, fecha_corte, fecha_actual)
    except ErrorOperacion as error:
        raise ErrorAplicacion(str(error), error.codigo, error.estado_http) from error
    except OperationalError as error:
        raise ErrorAplicacion("Database unavailable.", "BASE_DATOS_NO_DISPONIBLE", 503) from error
    respuesta = jsonify(resultado)
    respuesta.headers["Cache-Control"] = "no-store"
    return respuesta
