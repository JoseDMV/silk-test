from datetime import date

import pytest

from aplicacion import crear_aplicacion
from aplicacion.extensiones import base_datos
from utilidades.preparar_demostracion import cargar_datos_demostracion

pytestmark = pytest.mark.integracion


@pytest.fixture
def aplicaciones_enero(conexion, base_pruebas, monkeypatch):
    monkeypatch.setattr("aplicacion.fechas.fecha_actual_colombia", lambda: date(2027, 1, 15))
    normal = crear_aplicacion(
        {
            "TESTING": True,
            "SQLALCHEMY_DATABASE_URI": base_pruebas,
            "MODO_DEMOSTRACION": False,
            "FECHA_DEMOSTRACION": "",
        }
    )
    demo = crear_aplicacion(
        {
            "TESTING": True,
            "SQLALCHEMY_DATABASE_URI": base_pruebas,
            "MODO_DEMOSTRACION": True,
            "FECHA_DEMOSTRACION": "2026-12-28",
        }
    )
    with demo.app_context():
        cargar_datos_demostracion(base_datos.session)
    yield normal, demo
    for app in (normal, demo):
        with app.app_context():
            base_datos.session.remove()
            base_datos.engine.dispose()


def solicitud():
    return {
        "cliente_id": "11111111-1111-4111-8111-111111111111",
        "monto": "1000.00",
        "tasa": "0.12",
        "tipo_tasa": "NMV",
        "plazo_meses": 1,
        "modalidad_pago": "cuota_fija",
    }


def prueba_enero_normal_sigue_exigiendo_certificacion_vigente(aplicaciones_enero):
    normal, _ = aplicaciones_enero
    respuesta = normal.test_client().post("/api/v1/loans", json=solicitud())
    assert respuesta.status_code == 503
    assert respuesta.json["error"]["codigo"] == "TASA_USURA_NO_DISPONIBLE"


def prueba_enero_demo_recorre_credito_pago_reintento_y_extracto(aplicaciones_enero):
    _, demo = aplicaciones_enero
    cliente = demo.test_client()
    creado = cliente.post("/api/v1/loans", json=solicitud())
    assert creado.status_code == 201, creado.json
    assert creado.json["credito"]["fecha_desembolso"] == "2026-12-28"
    credito = creado.json["credito"]["id"]
    pago = {"monto": "100.00", "medio_pago": "PSE", "referencia_pago": "DEMO-ENERO"}
    ruta = f"/api/v1/loans/{credito}/payments"
    original = cliente.post(ruta, json=pago)
    repetido = cliente.post(ruta, json=pago)
    assert original.status_code == 201
    assert original.json["pago"]["fecha_pago"] == "2026-12-28"
    assert repetido.status_code == 200 and repetido.json == original.json
    extracto = cliente.get(f"/api/v1/loans/{credito}/statement")
    assert extracto.status_code == 200
    assert extracto.json["fecha_corte"] == "2026-12-28"
    assert extracto.json["resumen"]["capital_pendiente"] == "900.00"
    assert len(extracto.json["pagos"]) == 1
    assert extracto.headers["X-Modo-Demostracion"] == "true"


def prueba_cliente_no_cambia_reloj_mediante_el_json(aplicaciones_enero):
    _, demo = aplicaciones_enero
    datos = {**solicitud(), "fecha_desembolso": "2027-01-15"}
    respuesta = demo.test_client().post("/api/v1/loans", json=datos)
    assert respuesta.status_code == 422
