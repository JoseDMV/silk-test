from decimal import Decimal

import pytest

from utilidades.generar_informe_financiero import resolver_ejercicio


@pytest.mark.parametrize("nombre", ["teorico", "practico"])
def prueba_casos_contables_conservan_partida_doble(nombre):
    caso = resolver_ejercicio()["casos"][nombre]
    assert len(caso["asientos"]) == 3
    for asiento in caso["asientos"]:
        movimientos = asiento["movimientos"]
        assert sum(fila["debito"] for fila in movimientos) == sum(
            fila["credito"] for fila in movimientos
        )
        assert all((fila["debito"] > 0) != (fila["credito"] > 0) for fila in movimientos)


@pytest.mark.parametrize(
    "nombre, interes, abono",
    [
        ("teorico", Decimal("200000.00"), Decimal("745595.97")),
        ("practico", Decimal("400000.00"), Decimal("1491191.93")),
    ],
)
def prueba_primer_recaudo_cancela_interes_y_no_repite_ingreso(nombre, interes, abono):
    caso = resolver_ejercicio()["casos"][nombre]
    desembolso, causacion, recaudo = caso["asientos"]
    ingreso = [fila for fila in causacion["movimientos"] if fila["cuenta"] == "410204"]
    assert ingreso == [{"cuenta": "410204", "debito": Decimal("0.00"), "credito": interes}]
    assert all(fila["cuenta"] != "410204" for fila in recaudo["movimientos"])
    movimientos = causacion["movimientos"] + recaudo["movimientos"]
    assert (
        sum(fila["debito"] - fila["credito"] for fila in movimientos if fila["cuenta"] == "160520")
        == 0
    )
    capital_desembolsado = desembolso["movimientos"][0]["debito"]
    abonos = sum(fila["credito"] for fila in recaudo["movimientos"] if fila["cuenta"] == "140805")
    assert abonos == abono
    assert capital_desembolsado - abonos == caso["plan"]["cuotas"][0]["saldo_capital"]


def prueba_mora_seis_usa_capital_vencido_y_conserva_escenario_puntual():
    informe = resolver_ejercicio()
    mora = informe["mora_cuota_seis"]
    assert mora["vencimiento"] == "2026-09-01"
    assert mora["fecha_pago"] == "2026-09-16"
    assert mora["capital_vencido"] == Decimal("1646396.38")
    assert mora["importe"] == Decimal("16901.78")
    plan = informe["casos"]["practico"]["plan"]
    assert plan["totales"]["intereses"] == Decimal("2694303.21")
    assert plan["totales"]["total_pagar"] == Decimal("22694303.21")
