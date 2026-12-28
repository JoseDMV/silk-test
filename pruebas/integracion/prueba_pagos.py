from concurrent.futures import ThreadPoolExecutor
from datetime import date
from decimal import Decimal
from threading import Barrier
from uuid import UUID, uuid4

import pytest
from sqlalchemy import event, func, select

from aplicacion import crear_aplicacion
from aplicacion.extensiones import base_datos
from aplicacion.modelos import (
    AplicacionPago,
    AsientoContable,
    Cargo,
    Cliente,
    Credito,
    CuentaContable,
    Cuota,
    EventoAuditoria,
    Pago,
    TasaUsura,
)
from aplicacion.servicios.contabilidad import cuenta_por_concepto, registrar_asiento
from utilidades.preparar_demostracion import CLIENTE_DEMO, cargar_datos_demostracion

pytestmark = pytest.mark.integracion


@pytest.fixture
def reloj():
    return {"fecha": date(2026, 12, 1)}


@pytest.fixture
def aplicacion(conexion, base_pruebas, monkeypatch, reloj):
    monkeypatch.setattr("aplicacion.rutas.creditos.fecha_negocio", lambda: reloj["fecha"])
    resultado = crear_aplicacion({"TESTING": True, "SQLALCHEMY_DATABASE_URI": base_pruebas})
    with resultado.app_context():
        cargar_datos_demostracion(base_datos.session)
        tasa = base_datos.session.scalar(select(TasaUsura))
        tasa.vigente_desde = date(2026, 1, 1)
        tasa.vigente_hasta = date(2027, 12, 31)
        tasa.tasa_efectiva_anual = Decimal("0.60")
        tasa.fuente = "Fuente sintética de pruebas; no certificación vigente"
        tasa.referencia_certificacion = "PRUEBA"
        base_datos.session.commit()
    yield resultado
    with resultado.app_context():
        base_datos.session.remove()
        base_datos.engine.dispose()


def crear_prestamo(aplicacion, tasa="0", plazo=1, cliente_id=CLIENTE_DEMO):
    respuesta = aplicacion.test_client().post(
        "/api/v1/loans",
        json={
            "cliente_id": str(cliente_id),
            "monto": "1000.00",
            "tasa": tasa,
            "tipo_tasa": "NMV",
            "plazo_meses": plazo,
            "modalidad_pago": "cuota_fija",
        },
    )
    assert respuesta.status_code == 201, respuesta.json
    return respuesta.json["credito"]["id"]


@pytest.fixture
def credito_id(aplicacion):
    return crear_prestamo(aplicacion)


def pagar(aplicacion, credito_id, monto="100.00", referencia="pago-1", medio="PSE", **campos):
    return aplicacion.test_client().post(
        f"/api/v1/loans/{credito_id}/payments",
        json={
            "monto": monto,
            "medio_pago": medio,
            "referencia_pago": referencia,
            **campos,
        },
    )


def contar(modelo):
    return base_datos.session.scalar(select(func.count()).select_from(modelo))


def prueba_pago_parcial_actualiza_saldo_y_asiento(aplicacion, credito_id):
    respuesta = pagar(aplicacion, credito_id)
    assert respuesta.status_code == 201, respuesta.json
    assert respuesta.headers["X-Pago-Repetido"] == "false"
    assert respuesta.json["credito"]["saldo_capital"] == "900.00"
    assert respuesta.json["credito"]["estado"] == "al_dia"
    assert respuesta.json["aplicaciones"][0]["concepto"] == "capital"
    with aplicacion.app_context():
        assert contar(Pago) == contar(AplicacionPago) == 1
        assert contar(AsientoContable) == 2
        pago = base_datos.session.scalar(select(Pago))
        assert pago.asiento.estado == "confirmado"
        assert sum(linea.debito for linea in pago.asiento.movimientos) == Decimal("100.00")
        assert sum(linea.credito for linea in pago.asiento.movimientos) == Decimal("100.00")


def prueba_reintento_devuelve_respuesta_original_tras_otro_pago(aplicacion, credito_id):
    original = pagar(aplicacion, credito_id)
    assert pagar(aplicacion, credito_id, referencia="pago-2").status_code == 201
    repetido = pagar(aplicacion, credito_id)
    assert repetido.status_code == 200
    assert repetido.headers["X-Pago-Repetido"] == "true"
    assert repetido.json == original.json
    with aplicacion.app_context():
        assert contar(Pago) == 2
        assert base_datos.session.get(Credito, UUID(credito_id)).saldo_capital == Decimal("800.00")


def prueba_reintento_al_dia_siguiente_conserva_fecha_original(aplicacion, credito_id, reloj):
    original = pagar(aplicacion, credito_id)
    reloj["fecha"] = date(2026, 12, 2)
    repetido = pagar(aplicacion, credito_id)
    assert repetido.status_code == 200
    assert repetido.json == original.json
    explicito = pagar(aplicacion, credito_id, fecha_pago="2026-12-01")
    assert explicito.status_code == 200
    assert explicito.json == original.json


def prueba_referencia_no_acepta_diferente_importe(aplicacion, credito_id):
    assert pagar(aplicacion, credito_id).status_code == 201
    respuesta = pagar(aplicacion, credito_id, monto="101.00")
    assert respuesta.status_code == 409
    assert respuesta.json["error"]["codigo"] == "REFERENCIA_EN_CONFLICTO"


def prueba_referencia_no_acepta_otro_credito(aplicacion, credito_id):
    otro = crear_prestamo(aplicacion)
    assert pagar(aplicacion, credito_id).status_code == 201
    assert pagar(aplicacion, otro).status_code == 409
    with aplicacion.app_context():
        assert base_datos.session.get(Credito, UUID(otro)).saldo_capital == Decimal("1000.00")


def prueba_distintos_canales_pueden_usar_misma_referencia(aplicacion, credito_id):
    assert pagar(aplicacion, credito_id).status_code == 201
    assert pagar(aplicacion, credito_id, medio="CORRESPONSAL_BANCARIO").status_code == 201
    with aplicacion.app_context():
        assert contar(Pago) == 2


def prueba_pago_completo_cierra_credito_y_reintento_sigue_valido(aplicacion, credito_id):
    respuesta = pagar(aplicacion, credito_id, monto="1000.00")
    assert respuesta.status_code == 201
    assert respuesta.json["credito"] == {
        "id": credito_id,
        "saldo_capital": "0.00",
        "estado": "pagado",
    }
    assert pagar(aplicacion, credito_id, monto="1000.00").status_code == 200
    assert pagar(aplicacion, credito_id, referencia="otro").status_code == 409


def prueba_exceso_rechazado_no_deja_pago_ni_asiento(aplicacion, credito_id):
    respuesta = pagar(aplicacion, credito_id, monto="1000.01")
    assert respuesta.status_code == 422
    assert respuesta.json["error"]["codigo"] == "PAGO_EXCEDE_DEUDA"
    with aplicacion.app_context():
        assert contar(Pago) == contar(AplicacionPago) == 0
        assert contar(AsientoContable) == 1


def prueba_fecha_historica_solo_se_acepta_para_reintentos(aplicacion, credito_id, reloj):
    reloj["fecha"] = date(2026, 12, 2)
    respuesta = pagar(aplicacion, credito_id, fecha_pago="2026-12-01")
    assert respuesta.status_code == 422


def prueba_credito_inexistente_responde_404(aplicacion):
    assert pagar(aplicacion, str(uuid4())).status_code == 404


def prueba_pago_prioriza_costas_seguro_mora_y_corriente(aplicacion, credito_id):
    with aplicacion.app_context(), base_datos.session.begin():
        credito = base_datos.session.get(Credito, UUID(credito_id))
        cuota = base_datos.session.scalar(select(Cuota).where(Cuota.credito_id == credito.id))
        for concepto in ("interes_corriente", "seguro", "costas_judiciales", "interes_mora"):
            codigo = cuenta_por_concepto(concepto, "A")
            asiento = registrar_asiento(
                base_datos.session,
                credito.id,
                "ajuste",
                uuid4().hex,
                date(2026, 12, 1),
                "Cargo sintético de prueba",
                [
                    (codigo, Decimal("10.00"), Decimal("0.00")),
                    ("410204", Decimal("0.00"), Decimal("10.00")),
                ],
            )
            base_datos.session.add(
                Cargo(
                    credito_id=credito.id,
                    cuota_id=cuota.id,
                    asiento_id=asiento.id,
                    concepto=concepto,
                    referencia_origen=uuid4().hex,
                    fecha_causacion=date(2026, 12, 1),
                    fecha_exigibilidad=date(2026, 12, 1),
                    importe=Decimal("10.00"),
                )
            )
    respuesta = pagar(aplicacion, credito_id, monto="35.00")
    assert respuesta.status_code == 201, respuesta.json
    assert [
        (fila["concepto"], fila["importe_aplicado"]) for fila in respuesta.json["aplicaciones"]
    ] == [
        ("costas_judiciales", "10.00"),
        ("seguro", "10.00"),
        ("interes_mora", "10.00"),
        ("interes_corriente", "5.00"),
    ]
    assert respuesta.json["credito"]["saldo_capital"] == "1000.00"


def prueba_intereses_diarios_cierran_exactamente_el_mes(aplicacion, reloj):
    identificador = crear_prestamo(aplicacion, tasa="0.24")
    reloj["fecha"] = date(2027, 1, 1)
    respuesta = pagar(aplicacion, identificador, monto="20.00")
    assert respuesta.status_code == 201, respuesta.json
    assert all(fila["concepto"] == "interes_corriente" for fila in respuesta.json["aplicaciones"])
    with aplicacion.app_context():
        cargos = base_datos.session.scalars(
            select(Cargo).where(
                Cargo.credito_id == UUID(identificador), Cargo.concepto == "interes_corriente"
            )
        ).all()
        assert len(cargos) == 31
        assert sum(cargo.importe for cargo in cargos) == Decimal("20.00")
        assert any(cargo.fecha_causacion.weekday() >= 5 for cargo in cargos)
        assert any(cargo.fecha_causacion == date(2026, 12, 25) for cargo in cargos)
    assert pagar(aplicacion, identificador, monto="1.00", referencia="segundo").status_code == 201
    with aplicacion.app_context():
        assert contar(Cargo) == 32


def prueba_mora_no_capitaliza_intereses_y_admite_pago_parcial(aplicacion, reloj):
    identificador = crear_prestamo(aplicacion, tasa="0.24")
    reloj["fecha"] = date(2027, 1, 16)
    respuesta = pagar(aplicacion, identificador, monto="5.00")
    assert respuesta.status_code == 201, respuesta.json
    assert {fila["concepto"] for fila in respuesta.json["aplicaciones"]} == {"interes_mora"}
    assert respuesta.json["credito"]["estado"] == "en_mora"
    with aplicacion.app_context():
        cargos = base_datos.session.scalars(
            select(Cargo).where(Cargo.credito_id == UUID(identificador))
        ).all()
        assert sum(
            cargo.importe for cargo in cargos if cargo.concepto == "interes_mora"
        ) == Decimal("15.00")
        assert sum(
            cargo.importe for cargo in cargos if cargo.concepto == "interes_corriente"
        ) == Decimal("20.00")
    assert (
        pagar(aplicacion, identificador, monto="30.00", referencia="intereses").status_code == 201
    )
    cierre = pagar(aplicacion, identificador, monto="1000.00", referencia="capital")
    assert cierre.status_code == 201
    assert cierre.json["credito"]["estado"] == "pagado"


def prueba_abono_anticipado_reduce_interes_futuro(aplicacion, reloj):
    identificador = crear_prestamo(aplicacion, tasa="0.24")
    assert pagar(aplicacion, identificador, monto="500.00").status_code == 201
    reloj["fecha"] = date(2026, 12, 2)
    respuesta = pagar(aplicacion, identificador, monto="0.32", referencia="interes")
    assert respuesta.status_code == 201
    assert respuesta.json["aplicaciones"][0]["concepto"] == "interes_corriente"
    reloj["fecha"] = date(2027, 1, 1)
    assert pagar(aplicacion, identificador, monto="1.00", referencia="tercero").status_code == 201
    with aplicacion.app_context():
        cargos = base_datos.session.scalars(
            select(Cargo).where(
                Cargo.credito_id == UUID(identificador), Cargo.concepto == "interes_corriente"
            )
        ).all()
        assert sum(cargo.importe for cargo in cargos) == Decimal("10.00")


def prueba_falta_certificacion_revierte_causacion_parcial(aplicacion, reloj):
    identificador = crear_prestamo(aplicacion, tasa="0.24")
    with aplicacion.app_context():
        tasa = base_datos.session.scalar(select(TasaUsura))
        tasa.vigente_hasta = date(2026, 12, 2)
        base_datos.session.commit()
    reloj["fecha"] = date(2026, 12, 3)
    respuesta = pagar(aplicacion, identificador)
    assert respuesta.status_code == 503
    with aplicacion.app_context():
        assert contar(Pago) == 0
        assert contar(Cargo) == contar(AsientoContable) == 1


def prueba_cambio_de_limite_se_aplica_por_fecha(aplicacion, reloj):
    identificador = crear_prestamo(aplicacion, tasa="0.24")
    with aplicacion.app_context():
        tasa = base_datos.session.scalar(select(TasaUsura))
        tasa.vigente_hasta = date(2026, 12, 31)
        base_datos.session.add(
            TasaUsura(
                modalidad_credito="consumo_ordinario",
                vigente_desde=date(2027, 1, 1),
                vigente_hasta=date(2027, 1, 31),
                tasa_efectiva_anual=Decimal("0.12"),
                fuente="Certificación sintética",
                referencia_certificacion="PRUEBA-ENERO",
            )
        )
        base_datos.session.commit()
    reloj["fecha"] = date(2027, 1, 1)
    assert pagar(aplicacion, identificador, monto="19.66").status_code == 201
    with aplicacion.app_context():
        cargos = base_datos.session.scalars(
            select(Cargo).where(Cargo.concepto == "interes_corriente")
        ).all()
        assert sum(cargo.importe for cargo in cargos) == Decimal("19.66")


def prueba_fallo_tardio_revierte_causacion_pago_y_saldo(aplicacion, reloj):
    identificador = crear_prestamo(aplicacion, tasa="0.24")
    reloj["fecha"] = date(2026, 12, 2)

    def fallar(mapeo, conexion, evento):
        if evento.entidad == "pagos":
            raise RuntimeError("Fallo controlado de auditoría de pago")

    event.listen(EventoAuditoria, "before_insert", fallar)
    try:
        respuesta = pagar(aplicacion, identificador)
    finally:
        event.remove(EventoAuditoria, "before_insert", fallar)
    assert respuesta.status_code == 500
    with aplicacion.app_context():
        assert contar(Pago) == contar(AplicacionPago) == 0
        assert contar(Cargo) == contar(AsientoContable) == 1
        assert base_datos.session.get(Credito, UUID(identificador)).saldo_capital == Decimal(
            "1000.00"
        )


@pytest.mark.parametrize("misma_referencia", [True, False])
def prueba_dos_pagos_simultaneos_no_duplican_ni_sobrepagan(
    aplicacion, credito_id, misma_referencia
):
    inicio = Barrier(2)

    def enviar(indice):
        inicio.wait(timeout=5)
        return pagar(
            aplicacion,
            credito_id,
            monto="600.00",
            referencia="igual" if misma_referencia else f"pago-{indice}",
            medio="PSE" if misma_referencia or indice == 0 else "CORRESPONSAL_BANCARIO",
        )

    with ThreadPoolExecutor(max_workers=2) as ejecutor:
        respuestas = list(ejecutor.map(enviar, range(2)))
    assert sorted(respuesta.status_code for respuesta in respuestas) == (
        [200, 201] if misma_referencia else [201, 422]
    )
    with aplicacion.app_context():
        assert contar(Pago) == 1
        assert base_datos.session.get(Credito, UUID(credito_id)).saldo_capital == Decimal("400.00")


def prueba_saldo_materializado_inconsistente_exige_conciliacion(aplicacion, credito_id):
    with aplicacion.app_context():
        credito = base_datos.session.get(Credito, UUID(credito_id))
        credito.saldo_capital = Decimal("900.00")
        base_datos.session.commit()
    respuesta = pagar(aplicacion, credito_id)
    assert respuesta.status_code == 409
    assert respuesta.json["error"]["codigo"] == "SALDO_INCONSISTENTE"


def prueba_cuenta_deshabilitada_no_deja_recaudo(aplicacion, credito_id):
    with aplicacion.app_context():
        cuenta = base_datos.session.get(CuentaContable, "111505")
        cuenta.permite_movimiento = False
        base_datos.session.commit()
    assert pagar(aplicacion, credito_id).status_code == 503
    with aplicacion.app_context():
        assert contar(Pago) == 0
        assert contar(AsientoContable) == 1


def prueba_historial_sin_causacion_previa_exige_reparacion(aplicacion, reloj):
    identificador = crear_prestamo(aplicacion, tasa="0.24")
    with aplicacion.app_context(), base_datos.session.begin():
        credito = base_datos.session.get(Credito, UUID(identificador))
        cargo = base_datos.session.scalar(select(Cargo).where(Cargo.credito_id == credito.id))
        asiento = registrar_asiento(
            base_datos.session,
            credito.id,
            "recaudo",
            "legado",
            date(2026, 12, 2),
            "Pago histórico sin causación previa",
            [
                ("111505", Decimal("100.00"), Decimal("0.00")),
                ("140805", Decimal("0.00"), Decimal("100.00")),
            ],
        )
        pago = Pago(
            credito_id=credito.id,
            asiento_id=asiento.id,
            fecha_pago=date(2026, 12, 2),
            monto=Decimal("100.00"),
            medio_pago="PSE",
            referencia_pago="legado",
            huella_solicitud="0" * 64,
        )
        base_datos.session.add(pago)
        base_datos.session.flush()
        base_datos.session.add(
            AplicacionPago(
                pago_id=pago.id,
                cargo_id=cargo.id,
                credito_id=credito.id,
                importe_aplicado=Decimal("100.00"),
            )
        )
        credito.saldo_capital = Decimal("900.00")
    reloj["fecha"] = date(2026, 12, 2)
    respuesta = pagar(aplicacion, identificador)
    assert respuesta.status_code == 409
    assert respuesta.json["error"]["codigo"] == "HISTORIAL_INCONSISTENTE"
    with aplicacion.app_context():
        assert contar(Pago) == 1
        assert contar(Cargo) == 1


def prueba_referencia_global_concurrente_no_cobra_a_dos_clientes(aplicacion, credito_id):
    with aplicacion.app_context():
        cliente = Cliente(
            tipo_documento="CC",
            numero_documento=uuid4().hex[:20],
            nombre="Otro cliente de prueba",
            correo="otro@example.invalid",
            ciudad="Bogotá",
            scoring=750,
            categoria_riesgo="A",
            ingresos_mensuales=Decimal("20000000.00"),
        )
        base_datos.session.add(cliente)
        base_datos.session.flush()
        otro_cliente = cliente.id
        base_datos.session.commit()
    otro_credito = crear_prestamo(aplicacion, cliente_id=otro_cliente)
    inicio = Barrier(2)

    def enviar(identificador):
        inicio.wait(timeout=5)
        return pagar(aplicacion, identificador, referencia="global").status_code

    with ThreadPoolExecutor(max_workers=2) as ejecutor:
        resultados = list(ejecutor.map(enviar, [credito_id, otro_credito]))
    assert sorted(resultados) == [201, 409]
    with aplicacion.app_context():
        assert contar(Pago) == 1
        saldos = base_datos.session.scalars(select(Credito.saldo_capital)).all()
        assert sorted(saldos) == [Decimal("900.00"), Decimal("1000.00")]
