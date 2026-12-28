from datetime import date
from decimal import Decimal
from uuid import UUID

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from aplicacion.extensiones import base_datos
from aplicacion.modelos import (
    AplicacionPago,
    Cargo,
    Credito,
    Pago,
)
from aplicacion.servicios.contabilidad import registrar_asiento
from aplicacion.servicios.idempotencia import obtener_huella
from aplicacion.servicios.reparacion import ErrorReparacion, Reparador, reparar_credito
from aplicacion.validaciones.pagos import SolicitudPago
from pruebas.ayudas_api import crear_prestamo, pagar
from pruebas.integracion.prueba_diagnostico import (
    causar_hasta,
    consultar,
    permitir_referencia_heredada,
)

pytestmark = pytest.mark.integracion


def reparar(aplicacion, credito, corte=date(2026, 12, 1), **opciones):
    with aplicacion.app_context(), Session(base_datos.engine) as sesion:
        return reparar_credito(
            sesion, UUID(credito), corte, "operador_prueba", "Caso de reparación", **opciones
        )


def aplicar(aplicacion, credito, corte=date(2026, 12, 1), **opciones):
    simulacion = reparar(aplicacion, credito, corte, **opciones)
    return reparar(
        aplicacion,
        credito,
        corte,
        aplicar=True,
        huella_esperada=simulacion["huella_inicial"],
        **opciones,
    )


def corromper_movimiento(conexion, asiento, cambio):
    assert (
        conexion.execute("SELECT current_database()").fetchone()[0].startswith("creditos_pruebas_")
    )
    conexion.execute("ALTER TABLE movimientos_contables DISABLE TRIGGER proteger_movimiento")
    conexion.execute("ALTER TABLE movimientos_contables DISABLE TRIGGER movimientos_cuadrados")
    if cambio == "descuadre":
        conexion.execute(
            "UPDATE movimientos_contables SET debito=110 WHERE asiento_id=%s AND debito>0",
            (asiento,),
        )
    else:
        conexion.execute(
            "UPDATE movimientos_contables SET codigo_cuenta='160520' "
            "WHERE asiento_id=%s AND codigo_cuenta='140805'",
            (asiento,),
        )
    conexion.execute("ALTER TABLE movimientos_contables ENABLE TRIGGER proteger_movimiento")
    conexion.execute("ALTER TABLE movimientos_contables ENABLE TRIGGER movimientos_cuadrados")
    conexion.commit()


def prueba_simulacion_no_guarda_y_aplicacion_corrige_saldo_con_auditoria(
    aplicacion, credito_id, conexion
):
    pagar(aplicacion, credito_id)
    conexion.execute("UPDATE creditos SET saldo_capital=850 WHERE id=%s", (credito_id,))
    conexion.commit()
    simulacion = reparar(aplicacion, credito_id)
    assert simulacion["estado_final"]["credito"]["saldo_capital"] == "900.00"
    assert conexion.execute(
        "SELECT saldo_capital FROM creditos WHERE id=%s", (credito_id,)
    ).fetchone()[0] == Decimal("850")
    conexion.commit()
    reparar(aplicacion, credito_id, aplicar=True, huella_esperada=simulacion["huella_inicial"])
    assert consultar(aplicacion)["resumen"]["estado"] == "sin_hallazgos"
    assert (
        conexion.execute(
            "SELECT count(*) FROM eventos_auditoria WHERE accion='reparar_cartera'"
        ).fetchone()[0]
        == 1
    )
    assert not reparar(aplicacion, credito_id)["acciones"]


def prueba_huella_obsoleta_rechaza_aplicacion(aplicacion, credito_id, conexion):
    pagar(aplicacion, credito_id)
    simulacion = reparar(aplicacion, credito_id)
    pagar(aplicacion, credito_id, referencia="otro")
    with pytest.raises(ErrorReparacion, match="cambiaron"):
        reparar(aplicacion, credito_id, aplicar=True, huella_esperada=simulacion["huella_inicial"])
    assert conexion.execute(
        "SELECT saldo_capital FROM creditos WHERE id=%s", (credito_id,)
    ).fetchone()[0] == Decimal("800")


@pytest.mark.parametrize("cambio", ["descuadre", "cuenta"])
def prueba_regenera_asiento_y_conserva_original(aplicacion, credito_id, conexion, cambio):
    respuesta = pagar(aplicacion, credito_id)
    original = respuesta.json["asiento_recaudo"]["id"]
    corromper_movimiento(conexion, original, cambio)
    lineas_antes = conexion.execute(
        "SELECT codigo_cuenta,debito,credito FROM movimientos_contables "
        "WHERE asiento_id=%s ORDER BY id",
        (original,),
    ).fetchall()
    conexion.commit()
    aplicar(aplicacion, credito_id)
    assert consultar(aplicacion)["resumen"]["estado"] == "sin_hallazgos"
    assert (
        conexion.execute(
            "SELECT codigo_cuenta,debito,credito FROM movimientos_contables "
            "WHERE asiento_id=%s ORDER BY id",
            (original,),
        ).fetchall()
        == lineas_antes
    )
    sustituto = conexion.execute(
        "SELECT asiento_sustituto_id FROM asientos_contables WHERE id=%s", (original,)
    ).fetchone()[0]
    if cambio == "descuadre":
        assert sustituto is not None
        assert (
            conexion.execute(
                "SELECT count(*) FROM eventos_auditoria WHERE accion='sustituir_asiento_legado'"
            ).fetchone()[0]
            == 1
        )
    else:
        assert sustituto is None
        assert (
            conexion.execute(
                "SELECT count(*) FROM asientos_contables WHERE asiento_revertido_id=%s", (original,)
            ).fetchone()[0]
            == 1
        )
    conexion.commit()
    assert not reparar(aplicacion, credito_id)["acciones"]


def prueba_recupera_fines_de_semana_y_reintento_no_duplica(aplicacion, conexion):
    credito = crear_prestamo(aplicacion, tasa="0.12")
    causar_hasta(aplicacion, credito, date(2026, 12, 4))
    aplicar(aplicacion, credito, date(2026, 12, 6))
    assert consultar(aplicacion, date(2026, 12, 6))["resumen"]["estado"] == "sin_hallazgos"
    assert (
        conexion.execute(
            "SELECT count(*) FROM cargos WHERE concepto='interes_corriente'"
        ).fetchone()[0]
        == 5
    )
    conteo = conexion.execute("SELECT count(*) FROM asientos_contables").fetchone()[0]
    conexion.commit()
    assert not aplicar(aplicacion, credito, date(2026, 12, 6))["acciones"]
    assert conexion.execute("SELECT count(*) FROM asientos_contables").fetchone()[0] == conteo


def prueba_recupera_mora_y_actualiza_estado(aplicacion, conexion):
    credito = crear_prestamo(aplicacion, tasa="0.12")
    conexion.execute("UPDATE creditos SET estado='al_dia' WHERE id=%s", (credito,))
    conexion.commit()
    resultado = aplicar(aplicacion, credito, date(2027, 2, 2))
    assert resultado["estado_final"]["credito"]["estado"] == "en_mora"
    assert conexion.execute(
        "SELECT sum(importe) FROM cargos WHERE concepto='interes_mora'"
    ).fetchone()[0] == Decimal("16.00")
    assert consultar(aplicacion, date(2027, 2, 2))["resumen"]["estado"] == "sin_hallazgos"


def prueba_reimputa_pago_historico_tras_recuperar_intereses(aplicacion):
    credito = crear_prestamo(aplicacion, tasa="0.12")
    fecha = date(2026, 12, 6)
    with aplicacion.app_context(), base_datos.session.begin():
        sesion = base_datos.session
        capital = sesion.scalar(select(Cargo).where(Cargo.concepto == "capital"))
        asiento = registrar_asiento(
            sesion,
            UUID(credito),
            "recaudo",
            "PSE:legado",
            fecha,
            "Recaudo heredado sin causación previa",
            [("111505", Decimal("100"), Decimal("0")), ("140805", Decimal("0"), Decimal("100"))],
        )
        solicitud = SolicitudPago(Decimal("100"), "PSE", "legado", fecha)
        pago = Pago(
            credito_id=UUID(credito),
            asiento_id=asiento.id,
            fecha_pago=fecha,
            monto=Decimal("100"),
            medio_pago="PSE",
            referencia_pago="legado",
            huella_solicitud=obtener_huella(UUID(credito), solicitud, fecha),
        )
        sesion.add(pago)
        sesion.flush()
        sesion.add(
            AplicacionPago(
                pago_id=pago.id,
                cargo_id=capital.id,
                credito_id=UUID(credito),
                importe_aplicado=Decimal("100"),
            )
        )
        registro = sesion.get(Credito, UUID(credito))
        registro.saldo_capital = Decimal("900")
        registro.estado = "al_dia"
    aplicar(aplicacion, credito, fecha)
    assert consultar(aplicacion, fecha)["resumen"]["estado"] == "sin_hallazgos"
    with aplicacion.app_context():
        assert base_datos.session.scalar(select(Credito.saldo_capital)) == Decimal("901.61")
        assert base_datos.session.scalar(select(func.count()).select_from(Pago)) == 1
        capital_aplicado = base_datos.session.scalar(
            select(AplicacionPago.importe_aplicado).join(Cargo).where(Cargo.concepto == "capital")
        )
        assert capital_aplicado == Decimal("98.39")


def prueba_duplicado_requiere_soporte_y_se_retira_con_auditoria(aplicacion, credito_id, conexion):
    primero = pagar(aplicacion, credito_id, referencia="evento-uno").json
    segundo = pagar(aplicacion, credito_id, referencia="evento-dos").json
    with permitir_referencia_heredada(conexion):
        conexion.execute(
            "UPDATE pagos SET referencia_pago='evento-uno' WHERE id=%s", (segundo["pago"]["id"],)
        )
        conexion.commit()
        with pytest.raises(ErrorReparacion, match="soporte"):
            reparar(aplicacion, credito_id)
        decision = [
            {
                "medio_pago": "PSE",
                "referencia_pago": "evento-uno",
                "pago_conservar": primero["pago"]["id"],
                "soporte": "Confirmación externa ficticia del test",
            }
        ]
        aplicar(aplicacion, credito_id, confirmaciones=decision)
        assert consultar(aplicacion)["resumen"]["estado"] == "sin_hallazgos"
        assert conexion.execute("SELECT count(*) FROM pagos").fetchone()[0] == 1
        assert conexion.execute(
            "SELECT saldo_capital FROM creditos WHERE id=%s", (credito_id,)
        ).fetchone()[0] == Decimal("900")
        assert (
            conexion.execute(
                "SELECT valores_anteriores FROM eventos_auditoria "
                "WHERE accion='retirar_pago_duplicado'"
            ).fetchone()[0]["id"]
            == segundo["pago"]["id"]
        )
        assert pagar(aplicacion, credito_id, referencia="evento-uno").status_code == 200


def prueba_fallo_tardio_revierte_todo(aplicacion, monkeypatch, conexion):
    credito = crear_prestamo(aplicacion, tasa="0.12")
    causar_hasta(aplicacion, credito, date(2026, 12, 4))
    antes = conexion.execute(
        "SELECT (SELECT count(*) FROM cargos),(SELECT count(*) FROM asientos_contables),"
        "(SELECT count(*) FROM eventos_auditoria)"
    ).fetchone()
    conexion.commit()

    def fallar(self):
        raise ErrorReparacion("Fallo intencional después de reconstruir")

    monkeypatch.setattr(Reparador, "actualizar_saldo_estado", fallar)
    with pytest.raises(ErrorReparacion):
        reparar(aplicacion, credito, date(2026, 12, 6), aplicar=True, huella_esperada="invalida")
    # La huella real permite llegar al fallo posterior y probar la atomicidad.
    monkeypatch.undo()
    huella = reparar(aplicacion, credito, date(2026, 12, 6))["huella_inicial"]
    monkeypatch.setattr(Reparador, "actualizar_saldo_estado", fallar)
    with pytest.raises(ErrorReparacion, match="intencional"):
        reparar(aplicacion, credito, date(2026, 12, 6), aplicar=True, huella_esperada=huella)
    despues = conexion.execute(
        "SELECT (SELECT count(*) FROM cargos),(SELECT count(*) FROM asientos_contables),"
        "(SELECT count(*) FROM eventos_auditoria)"
    ).fetchone()
    assert despues == antes


def prueba_banco_impide_sustitucion_sin_evidencia(aplicacion, credito_id, conexion):
    import psycopg

    pago = pagar(aplicacion, credito_id).json
    original = pago["asiento_recaudo"]["id"]
    corromper_movimiento(conexion, original, "descuadre")
    with aplicacion.app_context(), base_datos.session.begin():
        destino = registrar_asiento(
            base_datos.session,
            UUID(credito_id),
            "ajuste",
            "destino-prueba",
            date(2026, 12, 1),
            "Ajuste de prueba",
            [("111505", Decimal(100), Decimal(0)), ("140805", Decimal(0), Decimal(100))],
        )
        destino_id = destino.id
    with pytest.raises(psycopg.errors.CheckViolation, match="auditoría"):
        conexion.execute(
            "UPDATE asientos_contables SET asiento_sustituto_id=%s WHERE id=%s",
            (destino_id, original),
        )
    conexion.rollback()
    assert (
        conexion.execute(
            "SELECT asiento_sustituto_id FROM asientos_contables WHERE id=%s", (original,)
        ).fetchone()[0]
        is None
    )


def prueba_asiento_balanceado_requiere_reversion_incluso_con_evidencia(
    aplicacion, credito_id, conexion
):
    import json

    import psycopg

    original = pagar(aplicacion, credito_id).json["asiento_recaudo"]["id"]
    with aplicacion.app_context(), base_datos.session.begin():
        destino = registrar_asiento(
            base_datos.session,
            UUID(credito_id),
            "ajuste",
            "destino-prueba",
            date(2026, 12, 1),
            "Ajuste de prueba",
            [("111505", Decimal(100), Decimal(0)), ("140805", Decimal(0), Decimal(100))],
        )
        destino_id = destino.id
    conexion.execute(
        "INSERT INTO eventos_auditoria(credito_id,entidad,identificador_entidad,"
        "accion,actor,motivo,valores_nuevos) "
        "VALUES(%s,'asientos_contables',%s,'sustituir_asiento_legado',"
        "'prueba','No debe permitirse',%s)",
        (credito_id, original, json.dumps({"asiento_sustituto_id": str(destino_id)})),
    )
    with pytest.raises(psycopg.errors.ObjectNotInPrerequisiteState, match="reversión"):
        conexion.execute(
            "UPDATE asientos_contables SET asiento_sustituto_id=%s WHERE id=%s",
            (destino_id, original),
        )
    conexion.rollback()


def prueba_original_sustituido_no_admite_modificaciones(aplicacion, credito_id, conexion):
    import psycopg

    original = pagar(aplicacion, credito_id).json["asiento_recaudo"]["id"]
    corromper_movimiento(conexion, original, "descuadre")
    aplicar(aplicacion, credito_id)
    with pytest.raises(psycopg.errors.ObjectNotInPrerequisiteState):
        conexion.execute(
            "UPDATE asientos_contables SET descripcion='alteración' WHERE id=%s", (original,)
        )
    conexion.rollback()
    with pytest.raises(psycopg.errors.ObjectNotInPrerequisiteState):
        conexion.execute(
            "UPDATE movimientos_contables SET debito=100 WHERE asiento_id=%s AND debito>0",
            (original,),
        )
    conexion.rollback()
    assert len(consultar(aplicacion)["asientos_legados_sustituidos"]) == 1


def prueba_conflicto_de_montos_no_se_deduplica_con_soporte(aplicacion, credito_id, conexion):
    primero = pagar(aplicacion, credito_id, referencia="evento-uno").json
    segundo = pagar(aplicacion, credito_id, monto="200", referencia="evento-dos").json
    with permitir_referencia_heredada(conexion):
        conexion.execute(
            "UPDATE pagos SET referencia_pago='evento-uno' WHERE id=%s", (segundo["pago"]["id"],)
        )
        conexion.commit()
        decision = [
            {
                "medio_pago": "PSE",
                "referencia_pago": "evento-uno",
                "pago_conservar": primero["pago"]["id"],
                "soporte": "Soporte ficticio",
            }
        ]
        with pytest.raises(ErrorReparacion, match="montos o fechas distintos"):
            reparar(aplicacion, credito_id, confirmaciones=decision)
        assert conexion.execute("SELECT count(*) FROM pagos").fetchone()[0] == 2


def prueba_no_repara_corte_anterior_a_pago(aplicacion, credito_id, reloj):
    reloj["fecha"] = date(2026, 12, 2)
    assert pagar(aplicacion, credito_id).status_code == 201
    with pytest.raises(ErrorReparacion, match="corte anterior a pagos"):
        reparar(aplicacion, credito_id, date(2026, 12, 1))


def prueba_cambio_de_decision_invalida_huella(aplicacion, credito_id):
    pagar(aplicacion, credito_id)
    simulacion = reparar(aplicacion, credito_id)
    with pytest.raises(ErrorReparacion, match="cambiaron"):
        reparar(
            aplicacion,
            credito_id,
            aplicar=True,
            huella_esperada=simulacion["huella_inicial"],
            confirmaciones=[
                {
                    "medio_pago": "PSE",
                    "referencia_pago": "nuevo",
                    "pago_conservar": credito_id,
                    "soporte": "Otro plan",
                }
            ],
        )


def prueba_no_acepta_dos_decisiones_para_el_mismo_evento(aplicacion, credito_id):
    pagar(aplicacion, credito_id)
    decision = {
        "medio_pago": "PSE",
        "referencia_pago": "pago-1",
        "pago_conservar": credito_id,
        "soporte": "Ficticio",
    }
    with pytest.raises(ErrorReparacion, match="una decisión"):
        reparar(aplicacion, credito_id, confirmaciones=[decision, decision])
