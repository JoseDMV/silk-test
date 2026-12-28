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
    AsientoContable,
    Cargo,
    Cliente,
    Credito,
    CuentaContable,
    Cuota,
    EventoAuditoria,
    MovimientoContable,
    TasaUsura,
)
from pruebas.ayudas_bd import crear_cargo, preparar_credito
from utilidades.preparar_demostracion import CLIENTE_DEMO, cargar_datos_demostracion

pytestmark = pytest.mark.integracion
FECHA = date(2026, 12, 27)


@pytest.fixture
def aplicacion(conexion, base_pruebas, monkeypatch):
    monkeypatch.setattr("aplicacion.rutas.creditos.fecha_negocio", lambda: FECHA)
    resultado = crear_aplicacion(
        {
            "TESTING": True,
            "SQLALCHEMY_DATABASE_URI": base_pruebas,
            "LIMITE_ENDEUDAMIENTO": "0.35",
        }
    )
    with resultado.app_context():
        cargar_datos_demostracion(base_datos.session)
    yield resultado
    with resultado.app_context():
        base_datos.session.remove()
        base_datos.engine.dispose()


@pytest.fixture
def solicitud():
    return {
        "cliente_id": str(CLIENTE_DEMO),
        "monto": "20000000.00",
        "tasa": "0.24",
        "tipo_tasa": "NMV",
        "plazo_meses": 12,
        "modalidad_pago": "cuota_fija",
    }


def cantidad(modelo):
    return base_datos.session.scalar(select(func.count()).select_from(modelo))


def verificar_sin_creditos(aplicacion):
    with aplicacion.app_context():
        for modelo in (Credito, Cuota, Cargo, AsientoContable, MovimientoContable, EventoAuditoria):
            assert cantidad(modelo) == 0


def prueba_crea_credito_con_plan_capital_contabilidad_y_auditoria(aplicacion, solicitud):
    respuesta = aplicacion.test_client().post("/api/v1/loans", json=solicitud)
    assert respuesta.status_code == 201, respuesta.json
    datos = respuesta.json
    assert datos["credito"]["estado"] == "desembolsado"
    assert Decimal(datos["credito"]["saldo_capital"]) == Decimal("20000000.00")
    assert datos["credito"]["fecha_desembolso"] == "2026-12-27"
    assert len(datos["plan_pagos"]) == 12
    with aplicacion.app_context():
        credito = base_datos.session.get(Credito, UUID(datos["credito"]["id"]))
        assert credito.scoring_evaluado == 750
        assert credito.limite_endeudamiento == Decimal("0.35")
        assert credito.tasa_usura.tasa_efectiva_anual == Decimal("0.2927")
        assert cantidad(Cuota) == cantidad(Cargo) == 12
        assert cantidad(AsientoContable) == cantidad(EventoAuditoria) == 1
        assert cantidad(MovimientoContable) == 2
        assert all(cargo.concepto == "capital" for cargo in credito.cargos)
        assert sum(cargo.importe for cargo in credito.cargos) == credito.monto_aprobado
        assert credito.cuotas[0].fecha_vencimiento == date(2027, 1, 27)
        assert credito.cuotas[-1].saldo_capital_proyectado == Decimal("0.00")
        asiento = credito.asientos[0]
        assert asiento.estado == "confirmado"
        assert {
            linea.codigo_cuenta: (linea.debito, linea.credito) for linea in asiento.movimientos
        } == {
            "140805": (Decimal("20000000.00"), Decimal("0.00")),
            "111505": (Decimal("0.00"), Decimal("20000000.00")),
        }


def prueba_monto_aprobado_menor_financia_solo_el_aprobado(aplicacion, solicitud):
    solicitud["monto_aprobado"] = "10000000.00"
    respuesta = aplicacion.test_client().post("/api/v1/loans", json=solicitud)
    assert respuesta.status_code == 201
    assert Decimal(respuesta.json["credito"]["monto_solicitado"]) == Decimal("20000000")
    assert Decimal(respuesta.json["totales"]["capital"]) == Decimal("10000000")


@pytest.mark.parametrize("modalidad", ["cuota_fija", "abono_constante_capital"])
def prueba_acepta_tasa_efectiva_igual_al_limite(aplicacion, solicitud, modalidad):
    solicitud.update(tasa="0.2927", tipo_tasa="EA", modalidad_pago=modalidad)
    respuesta = aplicacion.test_client().post("/api/v1/loans", json=solicitud)
    assert respuesta.status_code == 201


def prueba_no_usa_la_tasa_nominal_para_comparar_usura(aplicacion, solicitud):
    solicitud["tasa"] = "0.28"
    respuesta = aplicacion.test_client().post("/api/v1/loans", json=solicitud)
    assert respuesta.status_code == 422
    assert respuesta.json["error"]["codigo"] == "TASA_EXCEDE_USURA"
    verificar_sin_creditos(aplicacion)


def prueba_cliente_inexistente_responde_404(aplicacion, solicitud):
    solicitud["cliente_id"] = str(uuid4())
    respuesta = aplicacion.test_client().post("/api/v1/loans", json=solicitud)
    assert respuesta.status_code == 404
    verificar_sin_creditos(aplicacion)


def prueba_scoring_600_no_es_elegible(aplicacion, solicitud):
    with aplicacion.app_context():
        cliente = base_datos.session.get(Cliente, CLIENTE_DEMO)
        cliente.scoring = 600
        base_datos.session.commit()
    respuesta = aplicacion.test_client().post("/api/v1/loans", json=solicitud)
    assert respuesta.status_code == 422
    assert respuesta.json["error"]["codigo"] == "SCORING_INSUFICIENTE"
    verificar_sin_creditos(aplicacion)


@pytest.mark.parametrize("causa", ["gastos", "otras_cuotas"])
def prueba_capacidad_considera_gastos_y_obligaciones(aplicacion, solicitud, causa):
    with aplicacion.app_context():
        cliente = base_datos.session.get(Cliente, CLIENTE_DEMO)
        if causa == "gastos":
            cliente.gastos_mensuales = Decimal("19500000")
        else:
            cliente.otras_cuotas_mensuales = Decimal("6500000")
        base_datos.session.commit()
    respuesta = aplicacion.test_client().post("/api/v1/loans", json=solicitud)
    assert respuesta.status_code == 422
    assert respuesta.json["error"]["codigo"] == "CAPACIDAD_INSUFICIENTE"
    verificar_sin_creditos(aplicacion)


@pytest.mark.parametrize("causa", ["ausente", "vencida", "modalidad"])
def prueba_sin_certificacion_aplicable_rechaza_creacion(aplicacion, solicitud, causa):
    with aplicacion.app_context():
        tasa = base_datos.session.scalar(select(TasaUsura))
        if causa == "ausente":
            base_datos.session.delete(tasa)
        elif causa == "vencida":
            tasa.vigente_hasta = date(2026, 12, 26)
        else:
            tasa.modalidad_credito = "otro_producto"
        base_datos.session.commit()
    respuesta = aplicacion.test_client().post("/api/v1/loans", json=solicitud)
    assert respuesta.status_code == 503
    assert respuesta.json["error"]["codigo"] == "TASA_USURA_NO_DISPONIBLE"
    verificar_sin_creditos(aplicacion)


def prueba_catalogo_incompleto_revierte_credito_y_plan(aplicacion, solicitud):
    with aplicacion.app_context():
        banco = base_datos.session.get(CuentaContable, "111505")
        banco.permite_movimiento = False
        base_datos.session.commit()
    respuesta = aplicacion.test_client().post("/api/v1/loans", json=solicitud)
    assert respuesta.status_code == 503
    verificar_sin_creditos(aplicacion)


@pytest.mark.parametrize("estado", ["en_mora", "al_dia"])
def prueba_mora_bloquea_aunque_estado_este_desactualizado(aplicacion, solicitud, conexion, estado):
    credito, cuota = preparar_credito(conexion)
    crear_cargo(conexion, credito, cuota)
    conexion.execute(
        "UPDATE creditos SET cliente_id=%s, estado=%s WHERE id=%s", (CLIENTE_DEMO, estado, credito)
    )
    conexion.commit()
    respuesta = aplicacion.test_client().post("/api/v1/loans", json=solicitud)
    assert respuesta.status_code == 422
    assert respuesta.json["error"]["codigo"] == "CLIENTE_EN_MORA"
    with aplicacion.app_context():
        assert cantidad(Credito) == 1


def prueba_fallo_tardio_revierte_toda_la_operacion(aplicacion, solicitud):
    def fallar_auditoria(mapeo, conexion, evento):
        raise RuntimeError("fallo controlado al guardar auditoría")

    event.listen(EventoAuditoria, "before_insert", fallar_auditoria)
    try:
        respuesta = aplicacion.test_client().post("/api/v1/loans", json=solicitud)
    finally:
        event.remove(EventoAuditoria, "before_insert", fallar_auditoria)
    assert respuesta.status_code == 500
    verificar_sin_creditos(aplicacion)


def prueba_solicitudes_simultaneas_comparten_capacidad_actualizada(aplicacion, solicitud):
    with aplicacion.app_context():
        cliente = base_datos.session.get(Cliente, CLIENTE_DEMO)
        cliente.ingresos_mensuales = Decimal("5000000")
        cliente.gastos_mensuales = Decimal("1000000")
        base_datos.session.commit()
    solicitud.update(monto="10000000.00", tasa="0", plazo_meses=6)
    inicio = Barrier(2)

    def solicitar():
        inicio.wait(timeout=5)
        return aplicacion.test_client().post("/api/v1/loans", json=solicitud).status_code

    with ThreadPoolExecutor(max_workers=2) as ejecutor:
        resultados = list(ejecutor.map(lambda _: solicitar(), range(2)))
    assert sorted(resultados) == [201, 422]
    with aplicacion.app_context():
        assert cantidad(Credito) == cantidad(AsientoContable) == 1
        assert cantidad(Cuota) == 6


def prueba_preparacion_demo_es_repetible_sin_sobrescribir(aplicacion):
    with aplicacion.app_context():
        resultado = cargar_datos_demostracion(base_datos.session)
        assert resultado["cuentas_nuevas"] == resultado["certificaciones_nuevas"] == 0
        assert cantidad(Cliente) == cantidad(TasaUsura) == 1
