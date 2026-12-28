from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import select

from aplicacion import crear_aplicacion
from aplicacion.extensiones import base_datos
from aplicacion.modelos import TasaUsura
from pruebas.ayudas_api import crear_prestamo
from utilidades.preparar_demostracion import cargar_datos_demostracion


@pytest.fixture
def reloj():
    return {"fecha": date(2026, 12, 1)}


@pytest.fixture
def aplicacion(conexion, base_pruebas, monkeypatch, reloj):
    monkeypatch.setattr("aplicacion.rutas.creditos.fecha_negocio", lambda: reloj["fecha"])
    resultado = crear_aplicacion({"TESTING": True, "SQLALCHEMY_DATABASE_URI": base_pruebas})
    with resultado.app_context():
        cargar_datos_demostracion(base_datos.session)
        tasa = base_datos.session.scalar(select(TasaUsura))
        tasa.vigente_desde = date(2026, 1, 1)
        tasa.vigente_hasta = date(2027, 12, 31)
        tasa.tasa_efectiva_anual = Decimal("0.60")
        tasa.fuente = "Fuente sintética de pruebas; no certificación vigente"
        tasa.referencia_certificacion = "PRUEBA"
        base_datos.session.commit()
    yield resultado
    with resultado.app_context():
        base_datos.session.remove()
        base_datos.engine.dispose()


@pytest.fixture
def credito_id(aplicacion):
    return crear_prestamo(aplicacion)
