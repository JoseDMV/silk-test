from decimal import Decimal

import pytest

from aplicacion import crear_aplicacion


@pytest.fixture
def cliente():
    aplicacion = crear_aplicacion(
        {
            "TESTING": True,
            "SQLALCHEMY_DATABASE_URI": "postgresql+psycopg://prueba@127.0.0.1:1/no_conectar",
        }
    )
    return aplicacion.test_client()


@pytest.fixture
def solicitud():
    return {
        "monto": "20000000.00",
        "tasa": "0.24",
        "tipo_tasa": "NMV",
        "plazo_meses": 12,
        "modalidad_pago": "cuota_fija",
        "fecha_desembolso": "2026-03-01",
    }


def prueba_simulacion_funciona_sin_base_y_devuelve_importes_exactos(cliente, solicitud):
    respuesta = cliente.post("/api/v1/loans/simulate", json=solicitud)
    assert respuesta.status_code == 200
    assert len(respuesta.json["cuotas"]) == 12
    assert respuesta.json["resumen"]["tasa_mensual"] == "0.020000000000"
    assert respuesta.json["totales"]["capital"] == "20000000.00"
    assert respuesta.json["cuotas"][-1]["saldo_capital"] == "0.00"
    assert respuesta.json["cuotas"][0]["fecha_vencimiento"] == "2026-04-01"


def prueba_json_numerico_conserva_centavos_cerca_del_limite(cliente):
    cuerpo = (
        '{"monto":9999999999999999.99,"tasa":0.0,"tipo_tasa":"EA",'
        '"plazo_meses":1,"modalidad_pago":"cuota_fija"}'
    )
    respuesta = cliente.post("/api/v1/loans/simulate", data=cuerpo, content_type="application/json")
    assert respuesta.status_code == 200
    assert respuesta.json["totales"]["capital"] == "9999999999999999.99"


@pytest.mark.parametrize(
    "campo, valor",
    [
        ("monto", "0"),
        ("monto", "-1"),
        ("monto", "0.001"),
        ("monto", "10000000000000000"),
        ("monto", True),
        ("monto", None),
        ("monto", "NaN"),
        ("monto", "Infinity"),
        ("tasa", "-0.01"),
        ("tasa", "0.1234567890123"),
        ("tasa", "NaN"),
        ("tipo_tasa", "MV"),
        ("tipo_tasa", []),
        ("plazo_meses", 0),
        ("plazo_meses", 601),
        ("plazo_meses", True),
        ("plazo_meses", "12"),
        ("plazo_meses", Decimal("12.0")),
        ("modalidad_pago", "fija"),
        ("modalidad_pago", {}),
        ("fecha_desembolso", "2026-02-30"),
        ("fecha_desembolso", "20260301"),
        ("fecha_desembolso", "9999-12-01"),
        ("fecha_desembolso", None),
    ],
)
def prueba_entrada_invalida_responde_422(cliente, solicitud, campo, valor):
    solicitud[campo] = valor
    respuesta = cliente.post("/api/v1/loans/simulate", json=solicitud)
    assert respuesta.status_code == 422
    assert respuesta.json["error"]["codigo"] == "DATOS_INVALIDOS"
    assert respuesta.json["error"]["id_solicitud"] == respuesta.headers["X-Request-ID"]


@pytest.mark.parametrize("cuerpo", [None, [], "texto", 12, {}])
def prueba_cuerpo_sin_campos_obligatorios_se_rechaza(cliente, cuerpo):
    respuesta = cliente.post(
        "/api/v1/loans/simulate",
        data=cliente.application.json.dumps(cuerpo),
        content_type="application/json",
    )
    assert respuesta.status_code == 422


def prueba_campos_desconocidos_se_rechazan(cliente, solicitud):
    solicitud["taza"] = "0.24"
    respuesta = cliente.post("/api/v1/loans/simulate", json=solicitud)
    assert respuesta.status_code == 422


def prueba_json_malformado_responde_400(cliente):
    respuesta = cliente.post(
        "/api/v1/loans/simulate", data='{"monto":', content_type="application/json"
    )
    assert respuesta.status_code == 400


def prueba_numero_json_no_finito_responde_400(cliente):
    respuesta = cliente.post(
        "/api/v1/loans/simulate", data='{"monto":NaN}', content_type="application/json"
    )
    assert respuesta.status_code == 400


def prueba_contenido_sin_tipo_json_responde_415(cliente):
    respuesta = cliente.post("/api/v1/loans/simulate", data="monto=10")
    assert respuesta.status_code == 415


def prueba_fecha_opcional_devuelve_fecha_y_vencimientos(cliente, solicitud):
    solicitud.pop("fecha_desembolso")
    respuesta = cliente.post("/api/v1/loans/simulate", json=solicitud)
    assert respuesta.status_code == 200
    assert len(respuesta.json["resumen"]["fecha_desembolso"]) == 10


def prueba_error_de_calculo_responde_422(cliente, solicitud):
    solicitud["monto"] = "0.01"
    respuesta = cliente.post("/api/v1/loans/simulate", json=solicitud)
    assert respuesta.status_code == 422
    assert respuesta.json["error"]["codigo"] == "SIMULACION_INVALIDA"
