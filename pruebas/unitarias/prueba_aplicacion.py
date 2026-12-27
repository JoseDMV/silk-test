import json
from io import StringIO
from uuid import UUID

import pytest
from sqlalchemy.exc import OperationalError

from aplicacion import crear_aplicacion
from aplicacion.errores import ErrorAplicacion
from aplicacion.extensiones import base_datos
from aplicacion.registros import FormatoJSON


@pytest.fixture
def aplicacion():
    return crear_aplicacion(
        {
            "TESTING": True,
            "SQLALCHEMY_DATABASE_URI": "postgresql+psycopg://prueba@127.0.0.1:1/no_conectar",
        }
    )


@pytest.fixture
def salida_registros(aplicacion):
    salida = StringIO()
    manejadores = [
        manejador
        for manejador in aplicacion.logger.handlers
        if isinstance(manejador.formatter, FormatoJSON)
    ]
    assert len(manejadores) == 1
    manejadores[0].setStream(salida)
    return salida


def prueba_salud_no_necesita_conexion_a_postgresql(aplicacion):
    respuesta = aplicacion.test_client().get("/api/v1/salud")
    assert respuesta.status_code == 200
    assert respuesta.json == {"estado": "activo"}
    UUID(respuesta.headers["X-Request-ID"])


def prueba_fabrica_permite_configuraciones_independientes(aplicacion):
    otra = crear_aplicacion(
        {
            "TESTING": True,
            "SQLALCHEMY_DATABASE_URI": "postgresql+psycopg://otro@127.0.0.1:1/otra_base",
        }
    )
    assert otra is not aplicacion
    with aplicacion.app_context():
        primer_motor = base_datos.engine
    with otra.app_context():
        assert base_datos.engine is not primer_motor
        assert base_datos.engine.url.database == "otra_base"
    assert primer_motor.url.database == "no_conectar"


def prueba_ruta_inexistente_responde_json_en_ingles(aplicacion):
    respuesta = aplicacion.test_client().get("/no-existe")
    assert respuesta.status_code == 404
    assert respuesta.json["error"] == {
        "codigo": "NOT_FOUND",
        "mensaje": "Not Found",
        "id_solicitud": respuesta.headers["X-Request-ID"],
    }


def prueba_metodo_invalido_conserva_cabecera_allow(aplicacion):
    respuesta = aplicacion.test_client().post("/api/v1/salud")
    assert respuesta.status_code == 405
    assert respuesta.json["error"]["mensaje"] == "Method Not Allowed"
    assert "GET" in respuesta.headers["Allow"]


def prueba_error_de_negocio_utiliza_formato_centralizado(aplicacion):
    @aplicacion.get("/prueba-error")
    def provocar_error():
        raise ErrorAplicacion("Invalid amount.", "IMPORTE_INVALIDO", 422)

    respuesta = aplicacion.test_client().get("/prueba-error")
    assert respuesta.status_code == 422
    assert respuesta.json["error"]["codigo"] == "IMPORTE_INVALIDO"
    assert respuesta.json["error"]["mensaje"] == "Invalid amount."


def prueba_error_inesperado_no_expone_detalles(aplicacion, salida_registros):
    @aplicacion.get("/prueba-error")
    def provocar_error():
        raise RuntimeError("clave_privada_no_publicar")

    respuesta = aplicacion.test_client().get("/prueba-error")
    salida = salida_registros.getvalue()
    assert respuesta.status_code == 500
    assert respuesta.json["error"]["mensaje"] == "Internal server error."
    assert "clave_privada_no_publicar" not in respuesta.text + salida
    registro = next(
        json.loads(linea)
        for linea in salida.splitlines()
        if json.loads(linea)["evento"] == "error_inesperado"
    )
    assert registro["tipo_error"] == "RuntimeError"
    assert registro["id_solicitud"] == respuesta.headers["X-Request-ID"]


def prueba_base_no_disponible_responde_503_sin_detalles(aplicacion, monkeypatch, salida_registros):
    def fallar_consulta(*argumentos, **opciones):
        raise OperationalError("SELECT secreto", {}, RuntimeError("clave_privada_no_publicar"))

    monkeypatch.setattr(base_datos.session, "execute", fallar_consulta)
    respuesta = aplicacion.test_client().get("/api/v1/disponibilidad")
    assert respuesta.status_code == 503
    assert respuesta.json["error"]["mensaje"] == "Database unavailable."
    assert "clave_privada_no_publicar" not in respuesta.text + salida_registros.getvalue()
    assert "SELECT secreto" not in respuesta.text


def prueba_registro_json_no_incluye_datos_de_la_solicitud(aplicacion, salida_registros):
    respuesta = aplicacion.test_client().get(
        "/api/v1/salud?documento=privado",
        headers={"Authorization": "Bearer clave_privada", "X-Request-ID": "no_confiable"},
    )
    salida = salida_registros.getvalue()
    (registro,) = [json.loads(linea) for linea in salida.splitlines()]
    assert registro["evento"] == "solicitud_http"
    assert registro["ruta"] == "/api/v1/salud"
    assert registro["estado_http"] == 200
    assert registro["duracion_ms"] >= 0
    assert registro["id_solicitud"] == respuesta.headers["X-Request-ID"]
    assert "privado" not in salida
    assert "clave_privada" not in salida
    assert "no_confiable" not in salida


def prueba_solicitudes_reciben_identificadores_distintos(aplicacion):
    cliente = aplicacion.test_client()
    primera = cliente.get("/api/v1/salud")
    segunda = cliente.get("/api/v1/salud")
    assert primera.headers["X-Request-ID"] != segunda.headers["X-Request-ID"]
