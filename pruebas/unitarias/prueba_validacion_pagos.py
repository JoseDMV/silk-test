from datetime import date
from decimal import Decimal
from uuid import UUID, uuid4

import pytest

from aplicacion.errores import ErrorAplicacion
from aplicacion.servicios.errores import ErrorOperacion
from aplicacion.servicios.finanzas import calcular_interes_simple, limitar_tasas
from aplicacion.servicios.idempotencia import obtener_huella
from aplicacion.servicios.imputacion import SaldoCargo, distribuir_pago
from aplicacion.servicios.simulacion import redondear_importe
from aplicacion.validaciones.pagos import validar_pago

FECHA = date(2026, 12, 28)


@pytest.mark.parametrize(
    "campo, valor",
    [
        ("monto", "0"),
        ("monto", "-1"),
        ("monto", "1.001"),
        ("monto", True),
        ("monto", "NaN"),
        ("medio_pago", "EFECTIVO"),
        ("medio_pago", []),
        ("referencia_pago", ""),
        ("referencia_pago", "   "),
        ("referencia_pago", "x" * 151),
        ("referencia_pago", "a\x00b"),
        ("referencia_pago", None),
        ("fecha_pago", "2026-12-29"),
        ("fecha_pago", "20261228"),
        ("fecha_pago", None),
    ],
)
def prueba_rechaza_pago_invalido(campo, valor):
    contenido = {"monto": "100.00", "medio_pago": "PSE", "referencia_pago": "pago-1"}
    contenido[campo] = valor
    with pytest.raises(ErrorAplicacion) as error:
        validar_pago(contenido, FECHA)
    assert error.value.estado_http == 422


def prueba_normaliza_importe_y_referencia_sin_inventar_fecha():
    datos = validar_pago({"monto": 100, "medio_pago": "PSE", "referencia_pago": " pago-1 "}, FECHA)
    assert str(datos.monto) == "100.00"
    assert datos.referencia_pago == "pago-1"
    assert datos.fecha_pago is None


@pytest.mark.parametrize("cuerpo", [None, [], {}, {"monto": 10}])
def prueba_exige_campos_del_pago(cuerpo):
    with pytest.raises(ErrorAplicacion):
        validar_pago(cuerpo, FECHA)


def prueba_huella_equivale_para_importes_y_fechas_normalizados():
    credito = uuid4()
    primero = validar_pago({"monto": "100", "medio_pago": "PSE", "referencia_pago": " p1 "}, FECHA)
    segundo = validar_pago(
        {
            "monto": "100.00",
            "medio_pago": "PSE",
            "referencia_pago": "p1",
            "fecha_pago": FECHA.isoformat(),
        },
        FECHA,
    )
    assert obtener_huella(credito, primero, FECHA) == obtener_huella(credito, segundo, FECHA)
    assert obtener_huella(uuid4(), primero, FECHA) != obtener_huella(credito, primero, FECHA)


def prueba_imputacion_respeta_cinco_prioridades_con_pago_parcial():
    conceptos = ["capital", "interes_corriente", "seguro", "interes_mora", "costas_judiciales"]
    cargos = [
        SaldoCargo(uuid4(), None, concepto, FECHA, Decimal("10.00")) for concepto in conceptos
    ]
    resultado = distribuir_pago(Decimal("35.00"), cargos)
    assert [(cargo.concepto, importe) for cargo, importe in resultado] == [
        ("costas_judiciales", Decimal("10.00")),
        ("seguro", Decimal("10.00")),
        ("interes_mora", Decimal("10.00")),
        ("interes_corriente", Decimal("5.00")),
    ]


def prueba_desempate_atiende_vencimiento_y_luego_identificador():
    mayor = SaldoCargo(UUID(int=2), None, "capital", FECHA, Decimal("20.00"))
    menor = SaldoCargo(UUID(int=1), None, "capital", FECHA, Decimal("20.00"))
    antiguo = SaldoCargo(uuid4(), None, "capital", date(2026, 12, 1), Decimal("20.00"))
    resultado = distribuir_pago(Decimal("25.00"), [mayor, menor, antiguo])
    assert resultado == [(antiguo, Decimal("20.00")), (menor, Decimal("5.00"))]


def prueba_excedente_no_se_descarta():
    cargo = SaldoCargo(uuid4(), None, "capital", FECHA, Decimal("10.00"))
    with pytest.raises(ErrorOperacion, match="exceeds"):
        distribuir_pago(Decimal("10.01"), [cargo])


def prueba_mora_del_enunciado_con_interes_simple():
    assert calcular_interes_simple(Decimal("1000"), Decimal("0.03"), 15) == Decimal("15")


def prueba_mora_multiplica_mensual_por_uno_y_medio_si_cabe_en_usura():
    corriente, mora = limitar_tasas(Decimal("0.02"), Decimal("0.60"))
    assert corriente == Decimal("0.02")
    assert mora == Decimal("0.03")


def prueba_mora_se_limita_en_una_misma_base_mensual():
    corriente, mora = limitar_tasas(Decimal("0.02"), Decimal("0.268241794562545318301696"))
    assert abs(corriente - Decimal("0.02")) < Decimal("1e-40")
    assert abs(mora - Decimal("0.02")) < Decimal("1e-40")


def prueba_mora_cuota_seis_con_el_limite_supuesto_del_pdf():
    _, mora = limitar_tasas(Decimal("0.02"), Decimal("0.2762"))
    importe = calcular_interes_simple(Decimal("1646396.38"), mora, 15)
    assert redondear_importe(importe) == Decimal("16901.78")
