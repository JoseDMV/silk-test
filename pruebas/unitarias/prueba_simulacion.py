from datetime import date
from decimal import Decimal

import pytest

from aplicacion.servicios.simulacion import (
    DatosSimulacion,
    ErrorSimulacion,
    calcular_vencimiento,
    convertir_tasas,
    simular_credito,
)


def datos_prueba(**cambios):
    valores = {
        "monto": Decimal("1200.00"),
        "tasa": Decimal("0.12"),
        "tipo_tasa": "NMV",
        "plazo_meses": 3,
        "modalidad_pago": "cuota_fija",
        "fecha_desembolso": date(2026, 1, 31),
    }
    valores.update(cambios)
    return DatosSimulacion(**valores)


def prueba_nmv_se_convierte_a_mensual_y_efectiva():
    mensual, anual = convertir_tasas(Decimal("0.24"), "NMV")
    assert mensual == Decimal("0.02")
    assert anual == Decimal("0.268241794562545318301696")


def prueba_efectiva_anual_se_convierte_a_mensual():
    mensual, anual = convertir_tasas(Decimal("0.268241794562545318301696"), "EA")
    assert abs(mensual - Decimal("0.02")) < Decimal("1e-45")
    assert anual == Decimal("0.268241794562545318301696")


def prueba_cuota_fija_coincide_con_ejemplo_calculado_a_mano():
    resultado = simular_credito(datos_prueba())
    assert [fila["interes_corriente"] for fila in resultado["cuotas"]] == [
        Decimal("12.00"),
        Decimal("8.04"),
        Decimal("4.04"),
    ]
    assert [fila["abono_capital"] for fila in resultado["cuotas"]] == [
        Decimal("396.03"),
        Decimal("399.99"),
        Decimal("403.98"),
    ]
    assert [fila["valor_total"] for fila in resultado["cuotas"]] == [
        Decimal("408.03"),
        Decimal("408.03"),
        Decimal("408.02"),
    ]
    assert resultado["totales"]["intereses"] == Decimal("24.08")


def prueba_capital_constante_produce_cuotas_decrecientes():
    resultado = simular_credito(datos_prueba(modalidad_pago="abono_constante_capital"))
    assert [fila["abono_capital"] for fila in resultado["cuotas"]] == [Decimal("400.00")] * 3
    assert [fila["valor_total"] for fila in resultado["cuotas"]] == [
        Decimal("412.00"),
        Decimal("408.00"),
        Decimal("404.00"),
    ]
    assert resultado["resumen"]["cuota_regular"] is None


@pytest.mark.parametrize("modalidad", ["cuota_fija", "abono_constante_capital"])
def prueba_cero_interes_ajusta_ultima_cuota_sin_perder_capital(modalidad):
    resultado = simular_credito(
        datos_prueba(monto=Decimal("100.00"), tasa=Decimal("0"), modalidad_pago=modalidad)
    )
    assert [fila["abono_capital"] for fila in resultado["cuotas"]] == [
        Decimal("33.33"),
        Decimal("33.33"),
        Decimal("33.34"),
    ]
    assert resultado["totales"]["intereses"] == 0
    assert resultado["cuotas"][-1]["saldo_capital"] == 0


@pytest.mark.parametrize("modalidad", ["cuota_fija", "abono_constante_capital"])
@pytest.mark.parametrize("tipo_tasa", ["NMV", "EA"])
def prueba_plan_conserva_capital_y_totales_del_ejercicio(modalidad, tipo_tasa):
    resultado = simular_credito(
        datos_prueba(
            monto=Decimal("20000000.00"),
            tasa=Decimal("0.24"),
            plazo_meses=12,
            modalidad_pago=modalidad,
            tipo_tasa=tipo_tasa,
            fecha_desembolso=date(2026, 3, 1),
        )
    )
    saldo = Decimal("20000000.00")
    for fila in resultado["cuotas"]:
        assert fila["abono_capital"] > 0
        assert fila["saldo_capital"] == saldo - fila["abono_capital"]
        assert fila["valor_total"] == sum(
            fila[campo]
            for campo in ("abono_capital", "interes_corriente", "seguro_vida", "otros_conceptos")
        )
        saldo = fila["saldo_capital"]
    assert len(resultado["cuotas"]) == 12
    assert saldo == 0
    assert resultado["totales"]["capital"] == Decimal("20000000.00")
    assert resultado["totales"]["total_pagar"] == (
        resultado["totales"]["capital"] + resultado["totales"]["intereses"]
    )


@pytest.mark.parametrize(
    "fecha, meses, esperado",
    [
        (date(2026, 1, 31), 1, date(2026, 2, 28)),
        (date(2026, 1, 31), 2, date(2026, 3, 31)),
        (date(2028, 1, 31), 1, date(2028, 2, 29)),
        (date(2026, 12, 15), 2, date(2027, 2, 15)),
    ],
)
def prueba_vencimientos_conservan_el_dia_original(fecha, meses, esperado):
    assert calcular_vencimiento(fecha, meses) == esperado


def prueba_una_cuota_cobra_todo_el_capital_y_un_mes_de_interes():
    resultado = simular_credito(datos_prueba(plazo_meses=1))
    assert resultado["cuotas"][0]["abono_capital"] == Decimal("1200.00")
    assert resultado["cuotas"][0]["valor_total"] == Decimal("1212.00")


def prueba_monto_insuficiente_para_el_plazo_se_rechaza():
    with pytest.raises(ErrorSimulacion, match="too small"):
        simular_credito(datos_prueba(monto=Decimal("0.01")))


def prueba_redondeo_que_agota_capital_antes_del_plazo_se_rechaza():
    with pytest.raises(ErrorSimulacion, match="cent precision"):
        simular_credito(datos_prueba(monto=Decimal("0.06"), tasa=Decimal(0), plazo_meses=4))
