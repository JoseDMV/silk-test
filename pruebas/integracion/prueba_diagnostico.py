from contextlib import contextmanager
from datetime import date
from decimal import Decimal
from uuid import UUID

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from aplicacion.extensiones import base_datos
from aplicacion.modelos import Credito
from aplicacion.servicios.causacion import causar_intereses
from aplicacion.servicios.diagnostico import diagnosticar
from pruebas.ayudas_api import crear_prestamo, pagar

pytestmark = pytest.mark.integracion


def consultar(aplicacion, fecha=date(2026, 12, 1), maximo=100):
    with aplicacion.app_context(), Session(base_datos.engine) as sesion:
        return diagnosticar(sesion, fecha, maximo)


def causar_hasta(aplicacion, credito_id, fecha):
    with aplicacion.app_context(), base_datos.session.begin():
        credito = base_datos.session.get(Credito, UUID(credito_id))
        causar_intereses(base_datos.session, credito, fecha)


@contextmanager
def permitir_referencia_heredada(conexion):
    nombre = conexion.execute("SELECT current_database()").fetchone()[0]
    assert nombre.startswith("creditos_pruebas_")
    conexion.execute("ALTER TABLE pagos DROP CONSTRAINT pago_referencia_unica")
    conexion.commit()
    try:
        yield
    finally:
        conexion.execute("TRUNCATE pagos CASCADE")
        conexion.execute(
            "ALTER TABLE pagos ADD CONSTRAINT pago_referencia_unica "
            "UNIQUE (medio_pago, referencia_pago)"
        )
        conexion.commit()


def prueba_diagnostico_sano_no_modifica_datos(aplicacion, credito_id, conexion):
    assert pagar(aplicacion, credito_id).status_code == 201
    consulta = (
        "SELECT (SELECT count(*) FROM pagos), (SELECT count(*) FROM cargos), "
        "(SELECT count(*) FROM asientos_contables), (SELECT count(*) FROM eventos_auditoria), "
        "saldo_capital, estado, actualizado_en FROM creditos WHERE id = %s"
    )
    antes = conexion.execute(consulta, (credito_id,)).fetchone()
    conexion.commit()
    informe = consultar(aplicacion)
    assert informe["resumen"] == {"hallazgos": 0, "estado": "sin_hallazgos"}
    assert conexion.execute(consulta, (credito_id,)).fetchone() == antes


@pytest.mark.parametrize("segundo_monto", ["100.00", "200.00"])
def prueba_detecta_referencias_heredadas_duplicadas_o_conflictivas(
    aplicacion, credito_id, conexion, segundo_monto
):
    assert pagar(aplicacion, credito_id, referencia="evento-uno").status_code == 201
    segundo = pagar(aplicacion, credito_id, monto=segundo_monto, referencia="evento-dos")
    assert segundo.status_code == 201
    with permitir_referencia_heredada(conexion):
        conexion.execute(
            "UPDATE pagos SET referencia_pago='evento-uno' WHERE id=%s",
            (segundo.json["pago"]["id"],),
        )
        conexion.commit()
        consultas = consultar(aplicacion)["consultas"]
        if segundo_monto == "100.00":
            assert consultas["pagos_duplicados"][0]["cantidad"] == 2
            assert not consultas["referencias_conflictivas"]
        else:
            assert not consultas["pagos_duplicados"]
            assert consultas["referencias_conflictivas"][0]["montos_distintos"] == 2


def prueba_referencia_de_otro_canal_no_es_duplicado(aplicacion, credito_id):
    assert pagar(aplicacion, credito_id).status_code == 201
    assert pagar(aplicacion, credito_id, medio="CORRESPONSAL_BANCARIO").status_code == 201
    assert consultar(aplicacion)["resumen"]["estado"] == "sin_hallazgos"


def prueba_detecta_asiento_heredado_descuadrado(aplicacion, credito_id, conexion):
    pago = pagar(aplicacion, credito_id)
    identificador = pago.json["asiento_recaudo"]["id"]
    assert (
        conexion.execute("SELECT current_database()").fetchone()[0].startswith("creditos_pruebas_")
    )
    # Solo la base desechable admite esta simulación de un registro heredado inválido.
    conexion.execute("ALTER TABLE movimientos_contables DISABLE TRIGGER proteger_movimiento")
    conexion.execute("ALTER TABLE movimientos_contables DISABLE TRIGGER movimientos_cuadrados")
    conexion.execute(
        "UPDATE movimientos_contables SET debito=110 WHERE asiento_id=%s AND debito>0",
        (identificador,),
    )
    conexion.execute("ALTER TABLE movimientos_contables ENABLE TRIGGER proteger_movimiento")
    conexion.execute("ALTER TABLE movimientos_contables ENABLE TRIGGER movimientos_cuadrados")
    conexion.commit()
    consultas = consultar(aplicacion)["consultas"]
    assert consultas["asientos_descuadrados"][0]["diferencia"] == Decimal("10.00")
    assert consultas["pagos_sin_cuadre"][0]["total_debito"] == Decimal("110.00")


def prueba_detecta_saldo_guardado_incorrecto_sin_confundir_el_mayor(
    aplicacion, credito_id, conexion
):
    assert pagar(aplicacion, credito_id).status_code == 201
    conexion.execute("UPDATE creditos SET saldo_capital=850 WHERE id=%s", (credito_id,))
    conexion.commit()
    consultas = consultar(aplicacion)["consultas"]
    assert consultas["capital_inconsistente"][0]["saldo_calculado"] == Decimal("900.00")
    assert not consultas["cartera_vs_libro"]


@pytest.mark.parametrize("corte, cantidad", [(date(2027, 1, 31), 0), (date(2027, 2, 1), 1)])
def prueba_mora_mayor_treinta_distingue_limite_y_pago_parcial(
    aplicacion, credito_id, conexion, corte, cantidad
):
    assert pagar(aplicacion, credito_id).status_code == 201
    conexion.commit()
    filas = consultar(aplicacion, corte)["consultas"]["creditos_mora_mayor_30"]
    assert len(filas) == cantidad
    if filas:
        assert filas[0]["dias_mora"] == 31
        assert filas[0]["importe_vencido_reconocido"] == Decimal("900.00")


def prueba_cuota_pagada_no_produce_falsa_mora(aplicacion, credito_id):
    assert pagar(aplicacion, credito_id, monto="1000.00").status_code == 201
    assert not consultar(aplicacion, date(2027, 2, 1))["consultas"]["creditos_mora_mayor_30"]


def prueba_detecta_capital_en_cuenta_equivocada_aunque_asiento_cuadre(
    aplicacion, credito_id, conexion
):
    identificador = conexion.execute(
        "SELECT id FROM asientos_contables WHERE credito_id=%s AND tipo_evento='desembolso'",
        (credito_id,),
    ).fetchone()[0]
    assert (
        conexion.execute("SELECT current_database()").fetchone()[0].startswith("creditos_pruebas_")
    )
    conexion.execute("ALTER TABLE movimientos_contables DISABLE TRIGGER proteger_movimiento")
    conexion.execute(
        "UPDATE movimientos_contables SET codigo_cuenta='160520' "
        "WHERE asiento_id=%s AND codigo_cuenta='140805'",
        (identificador,),
    )
    conexion.execute("SET CONSTRAINTS ALL IMMEDIATE")
    conexion.execute("ALTER TABLE movimientos_contables ENABLE TRIGGER proteger_movimiento")
    conexion.commit()
    consultas = consultar(aplicacion)["consultas"]
    assert not consultas["asientos_descuadrados"]
    assert consultas["cartera_vs_libro"][0]["diferencia"] == Decimal("1000.00")


@pytest.mark.parametrize(
    "ultimo, corte, fechas",
    [
        (date(2026, 12, 4), date(2026, 12, 6), {"2026-12-05", "2026-12-06"}),
        (date(2026, 12, 24), date(2026, 12, 25), {"2026-12-25"}),
    ],
)
def prueba_detecta_causacion_faltante_incluyendo_fin_de_semana_y_navidad(
    aplicacion, ultimo, corte, fechas
):
    credito = crear_prestamo(aplicacion, tasa="0.12")
    causar_hasta(aplicacion, credito, ultimo)
    informe = consultar(aplicacion, corte)
    faltantes = informe["intereses"]["faltantes"]
    assert {fila["fecha"] for fila in faltantes} == fechas
    assert all(fila["importe_esperado"] > 0 for fila in faltantes)
    assert not informe["intereses"]["errores_proyeccion"]
    assert not informe["intereses"]["diferencias"]


def prueba_causacion_completa_no_reporta_huecos(aplicacion):
    credito = crear_prestamo(aplicacion, tasa="0.12")
    causar_hasta(aplicacion, credito, date(2026, 12, 6))
    assert consultar(aplicacion, date(2026, 12, 6))["resumen"]["estado"] == "sin_hallazgos"


def prueba_falta_de_certificacion_no_se_presenta_como_resultado_sano(aplicacion, conexion):
    crear_prestamo(aplicacion, tasa="0.12")
    conexion.execute("UPDATE tasas_usura SET vigente_hasta='2026-12-02'")
    conexion.commit()
    informe = consultar(aplicacion, date(2026, 12, 6))
    assert informe["resumen"]["estado"] == "incompleto"
    assert informe["intereses"]["errores_proyeccion"][0]["codigo"] == "TASA_USURA_NO_DISPONIBLE"


def prueba_limite_de_revision_informa_creditos_pendientes(aplicacion):
    crear_prestamo(aplicacion)
    crear_prestamo(aplicacion)
    informe = consultar(aplicacion, maximo=1)
    assert informe["intereses"]["creditos_pendientes"] == 1
    assert informe["resumen"]["estado"] == "incompleto"


def prueba_postgres_impide_escrituras_durante_diagnostico(aplicacion, credito_id, monkeypatch):
    def intentar_escritura(sesion, credito, fecha):
        sesion.execute(
            text("UPDATE creditos SET saldo_capital=99 WHERE id=:id"), {"id": credito.id}
        )

    monkeypatch.setattr("aplicacion.servicios.diagnostico.revisar_intereses", intentar_escritura)
    with pytest.raises(DBAPIError) as error:
        consultar(aplicacion)
    assert error.value.orig.sqlstate == "25006"
    with aplicacion.app_context():
        assert base_datos.session.scalar(select(Credito.saldo_capital)) == Decimal("1000.00")
