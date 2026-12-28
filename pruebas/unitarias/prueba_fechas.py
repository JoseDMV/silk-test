from datetime import date

import pytest

from aplicacion import crear_aplicacion
from aplicacion.fechas import configurar_reloj, fecha_negocio


def crear_para_reloj(**valores):
    return crear_aplicacion(
        {
            "TESTING": True,
            "SQLALCHEMY_DATABASE_URI": "postgresql+psycopg://prueba@127.0.0.1:1/no_conectar",
            "MODO_DEMOSTRACION": False,
            "FECHA_DEMOSTRACION": "",
            **valores,
        }
    )


def prueba_modo_normal_usa_fecha_real_de_colombia(monkeypatch):
    monkeypatch.setattr("aplicacion.fechas.fecha_actual_colombia", lambda: date(2027, 1, 15))
    app = crear_para_reloj()
    with app.app_context():
        assert fecha_negocio() == date(2027, 1, 15)
    assert "X-Modo-Demostracion" not in app.test_client().get("/api/v1/salud").headers


def prueba_demo_usa_fecha_fija_aunque_calendario_sea_enero(monkeypatch):
    monkeypatch.setattr("aplicacion.fechas.fecha_actual_colombia", lambda: date(2027, 1, 15))
    app = crear_para_reloj(MODO_DEMOSTRACION=True, FECHA_DEMOSTRACION="2026-12-28")
    with app.app_context():
        assert fecha_negocio() == date(2026, 12, 28)
    respuesta = app.test_client().get("/api/v1/salud")
    assert respuesta.json == {
        "estado": "activo",
        "modo_demostracion": True,
        "fecha_negocio": "2026-12-28",
    }
    assert respuesta.headers["X-Modo-Demostracion"] == "true"
    assert respuesta.headers["X-Fecha-Negocio"] == "2026-12-28"
    assert app.test_client().get("/no-existe").headers["X-Modo-Demostracion"] == "true"


@pytest.mark.parametrize(
    "modo, fecha",
    [
        (False, "2026-12-28"),
        (True, ""),
        (True, "2026-02-30"),
        (True, "20261228"),
        ("quizas", ""),
        (1, ""),
    ],
)
def prueba_configuracion_invalida_falla_al_arrancar(modo, fecha):
    with pytest.raises(ValueError):
        crear_para_reloj(MODO_DEMOSTRACION=modo, FECHA_DEMOSTRACION=fecha)


def prueba_aplicaciones_no_comparten_fecha_fija():
    demo = crear_para_reloj(MODO_DEMOSTRACION=True, FECHA_DEMOSTRACION="2026-12-28")
    normal = crear_para_reloj()
    with demo.app_context():
        assert fecha_negocio() == date(2026, 12, 28)
    assert normal.config["FECHA_DEMOSTRACION"] is None


def prueba_utilidades_sin_flask_respetan_modo_explicito(monkeypatch):
    monkeypatch.setenv("MODO_DEMOSTRACION", "true")
    monkeypatch.setenv("FECHA_DEMOSTRACION", "2026-12-28")
    monkeypatch.setattr("aplicacion.fechas.fecha_actual_colombia", lambda: date(2027, 1, 15))
    assert fecha_negocio() == date(2026, 12, 28)
    configuracion = {}
    configurar_reloj(configuracion)
    assert configuracion["MODO_DEMOSTRACION"] is True


def prueba_simulador_sin_fecha_usa_el_reloj_de_demostracion():
    app = crear_para_reloj(MODO_DEMOSTRACION=True, FECHA_DEMOSTRACION="2026-12-15")
    respuesta = app.test_client().post(
        "/api/v1/loans/simulate",
        json={
            "monto": "1000.00",
            "tasa": "0.12",
            "tipo_tasa": "NMV",
            "plazo_meses": 1,
            "modalidad_pago": "cuota_fija",
        },
    )
    assert respuesta.status_code == 200
    assert respuesta.json["resumen"]["fecha_desembolso"] == "2026-12-15"
