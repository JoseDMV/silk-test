from uuid import uuid4

import psycopg
import pytest
from sqlalchemy import text

from aplicacion import crear_aplicacion
from aplicacion.extensiones import base_datos
from pruebas.conftest import parametros_conexion

pytestmark = pytest.mark.integracion


@pytest.fixture
def aplicacion(base_pruebas):
    resultado = crear_aplicacion({"TESTING": True, "SQLALCHEMY_DATABASE_URI": base_pruebas})
    yield resultado
    with resultado.app_context():
        base_datos.session.remove()
        base_datos.engine.dispose()


def prueba_disponibilidad_consulta_postgresql_real(aplicacion):
    respuesta = aplicacion.test_client().get("/api/v1/disponibilidad")
    assert respuesta.status_code == 200
    assert respuesta.json == {"estado": "disponible", "base_datos": "conectada"}


def prueba_error_revierte_operacion_pendiente(aplicacion, base_pruebas):
    documento = uuid4().hex

    @aplicacion.post("/prueba-transaccion")
    def provocar_error():
        base_datos.session.execute(
            text(
                "INSERT INTO clientes(tipo_documento, numero_documento, nombre, correo, ciudad, "
                "scoring, categoria_riesgo, ingresos_mensuales) "
                "VALUES ('CC', :documento, 'Prueba', 'prueba@example.com', "
                "'Bogotá', 700, 'A', 1000000)"
            ),
            {"documento": documento},
        )
        raise RuntimeError("fallo intencional antes de confirmar")

    cliente = aplicacion.test_client()
    respuesta = cliente.post("/prueba-transaccion")
    assert respuesta.status_code == 500
    assert cliente.get("/api/v1/disponibilidad").status_code == 200
    with psycopg.connect(**parametros_conexion(base_pruebas)) as conexion:
        cantidad = conexion.execute(
            "SELECT count(*) FROM clientes WHERE numero_documento = %s", (documento,)
        ).fetchone()[0]
    assert cantidad == 0
