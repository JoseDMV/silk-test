from datetime import date
from decimal import Decimal
from uuid import uuid4

import pytest
from werkzeug.datastructures import MultiDict

from aplicacion.errores import ErrorAplicacion
from aplicacion.servicios.extractos import CargoExtracto, dias_mora, sumar_conceptos
from aplicacion.validaciones.extractos import validar_corte

HOY = date(2026, 12, 28)


def prueba_sin_parametros_usa_fecha_del_servidor():
    assert validar_corte({}, HOY) == HOY


@pytest.mark.parametrize("valor", ["", "20261228", "2026-02-30", "2026-12-29", None])
def prueba_corte_invalido_se_rechaza(valor):
    with pytest.raises(ErrorAplicacion) as error:
        validar_corte({"fecha_corte": valor}, HOY)
    assert error.value.estado_http == 422


def prueba_corte_historico_valido():
    assert validar_corte({"fecha_corte": "2026-12-01"}, HOY) == date(2026, 12, 1)


def prueba_parametro_desconocido_se_rechaza():
    with pytest.raises(ErrorAplicacion):
        validar_corte({"fecha": "2026-12-01"}, HOY)


def prueba_corte_repetido_no_se_interpreta_ambiguamente():
    parametros = MultiDict([("fecha_corte", "2026-12-01"), ("fecha_corte", "2026-12-02")])
    with pytest.raises(ErrorAplicacion):
        validar_corte(parametros, HOY)


def prueba_suma_conceptos_distingue_generado_aplicado_y_pendiente():
    cargos = [
        CargoExtracto(uuid4(), None, "capital", HOY, Decimal("100.00"), Decimal("40.00"), True),
        CargoExtracto(
            None, None, "interes_corriente", HOY, Decimal("2.00"), Decimal("0.00"), False
        ),
    ]
    assert sumar_conceptos(cargos, "importe")["total"] == Decimal("102.00")
    assert sumar_conceptos(cargos, "aplicado")["total"] == Decimal("40.00")
    assert sumar_conceptos(cargos, "saldo")["total"] == Decimal("62.00")


def prueba_mora_solo_considera_deuda_vencida_con_saldo():
    cargos = [
        CargoExtracto(
            uuid4(), None, "capital", date(2026, 12, 1), Decimal("100"), Decimal("100"), True
        ),
        CargoExtracto(
            uuid4(), None, "capital", date(2026, 12, 20), Decimal("100"), Decimal("0"), True
        ),
        CargoExtracto(uuid4(), None, "interes_mora", HOY, Decimal("1"), Decimal("0"), True),
    ]
    assert dias_mora(cargos, HOY) == 8
