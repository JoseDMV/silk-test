from datetime import date
from decimal import Decimal

import pytest

from aplicacion.errores import ErrorAplicacion
from aplicacion.politicas import validar_limite_endeudamiento
from aplicacion.validaciones.creditos import validar_creacion

FECHA = date(2026, 12, 27)


@pytest.fixture
def solicitud():
    return {
        "cliente_id": "11111111-1111-4111-8111-111111111111",
        "monto": "20000000.00",
        "tasa": "0.24",
        "tipo_tasa": "NMV",
        "plazo_meses": 12,
        "modalidad_pago": "cuota_fija",
    }


def prueba_creacion_usa_monto_aprobado_y_fecha_del_servidor(solicitud):
    solicitud["monto_aprobado"] = "10000000.00"
    resultado = validar_creacion(solicitud, FECHA)
    assert resultado.monto_solicitado == Decimal("20000000.00")
    assert resultado.condiciones.monto == Decimal("10000000.00")
    assert resultado.condiciones.fecha_desembolso == FECHA


@pytest.mark.parametrize(
    "campo, valor",
    [
        ("cliente_id", "no-es-uuid"),
        ("cliente_id", None),
        ("cliente_id", True),
        ("monto_aprobado", "20000000.01"),
        ("monto_aprobado", "0"),
        ("monto_aprobado", "1.001"),
        ("fecha_desembolso", "2026-12-26"),
        ("fecha_desembolso", "2026-12-28"),
    ],
)
def prueba_creacion_rechaza_datos_incompatibles(solicitud, campo, valor):
    solicitud[campo] = valor
    with pytest.raises(ErrorAplicacion) as error:
        validar_creacion(solicitud, FECHA)
    assert error.value.estado_http == 422


@pytest.mark.parametrize("contenido", [[], None, {}, {"cliente_id": "incompleto"}])
def prueba_creacion_exige_objeto_con_campos_requeridos(contenido):
    with pytest.raises(ErrorAplicacion):
        validar_creacion(contenido, FECHA)


def prueba_creacion_no_permite_alterar_politica_desde_json(solicitud):
    solicitud["limite_endeudamiento"] = "1"
    with pytest.raises(ErrorAplicacion):
        validar_creacion(solicitud, FECHA)


@pytest.mark.parametrize(
    "valor", ["0", "1.01", "NaN", "Infinity", True, "texto", "0.1234567890123"]
)
def prueba_politica_rechaza_configuracion_invalida(valor):
    with pytest.raises(ValueError):
        validar_limite_endeudamiento(valor)


def prueba_politica_acepta_limite_configurado():
    assert validar_limite_endeudamiento("0.35") == Decimal("0.35")
