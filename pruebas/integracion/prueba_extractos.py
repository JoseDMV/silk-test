from concurrent.futures import ThreadPoolExecutor
from datetime import date
from decimal import Decimal
from threading import Event, current_thread
from uuid import UUID, uuid4

import pytest
from sqlalchemy import event, func, select

from aplicacion.extensiones import base_datos
from aplicacion.modelos import Cargo, Cliente, Credito, TasaUsura
from aplicacion.servicios.contabilidad import registrar_asiento
from pruebas.ayudas_api import crear_prestamo, pagar
from utilidades.preparar_demostracion import CLIENTE_DEMO

pytestmark = pytest.mark.integracion


def consultar(aplicacion, credito_id, **parametros):
    return aplicacion.test_client().get(
        f"/api/v1/loans/{credito_id}/statement", query_string=parametros
    )


def inventario():
    return {
        tabla.name: base_datos.session.scalar(select(func.count()).select_from(tabla))
        for tabla in base_datos.metadata.sorted_tables
    }


def prueba_extracto_muestra_capital_pago_y_cuotas(aplicacion, credito_id):
    assert pagar(aplicacion, credito_id, monto="100.00").status_code == 201
    respuesta = consultar(aplicacion, credito_id)
    assert respuesta.status_code == 200, respuesta.json
    assert respuesta.headers["Cache-Control"] == "no-store"
    datos = respuesta.json
    assert datos["resumen"]["capital_pendiente"] == "900.00"
    assert datos["resumen"]["total_pendiente"] == "900.00"
    assert datos["resumen"]["dias_mora"] == 0
    assert len(datos["pagos"]) == 1
    cuota = datos["cuotas_pendientes"][0]
    assert cuota["estado"] == "parcial"
    assert cuota["programado"]["capital"] == "1000.00"
    assert cuota["aplicado"]["capital"] == "100.00"
    assert cuota["pendiente_al_corte"]["capital"] == "900.00"
    assert cuota["aplicaciones"][0]["importe_aplicado"] == "100.00"
    assert datos["conciliacion"]["saldo_capital_consistente"] is True


def prueba_get_no_escribe_y_repite_resultado(aplicacion, reloj):
    identificador = crear_prestamo(aplicacion, tasa="0.24")
    reloj["fecha"] = date(2027, 1, 1)
    with aplicacion.app_context():
        antes = inventario()
        registrado = base_datos.session.get(Credito, UUID(identificador)).actualizado_en
    primero = consultar(aplicacion, identificador)
    segundo = consultar(aplicacion, identificador)
    assert primero.status_code == segundo.status_code == 200, primero.json
    assert primero.json == segundo.json
    assert primero.json["resumen"]["intereses_corrientes_causados_no_cobrados"] == "20.00"
    assert primero.json["causacion"]["interes_corriente_contabilizado_pendiente"] == "0.00"
    assert primero.json["causacion"]["interes_corriente_por_contabilizar"] == "20.00"
    with aplicacion.app_context():
        assert inventario() == antes
        credito = base_datos.session.get(Credito, UUID(identificador))
        assert credito.actualizado_en == registrado
        assert credito.estado == "desembolsado"


def prueba_transaccion_postgresql_es_de_lectura_repetible(aplicacion, credito_id):
    configuracion = []
    with aplicacion.app_context():
        motor = base_datos.engine

    def comprobar(conexion, cursor, sentencia, parametros, contexto, varios):
        if not configuracion and sentencia.lstrip().upper().startswith("SELECT"):
            cursor.execute("SHOW transaction_read_only")
            lectura = cursor.fetchone()[0]
            cursor.execute("SHOW transaction_isolation")
            configuracion.append((lectura, cursor.fetchone()[0]))

    event.listen(motor, "before_cursor_execute", comprobar)
    try:
        respuesta = consultar(aplicacion, credito_id)
    finally:
        event.remove(motor, "before_cursor_execute", comprobar)
    assert respuesta.status_code == 200, respuesta.json
    assert configuracion == [("on", "repeatable read")]
    assert pagar(aplicacion, credito_id).status_code == 201


def prueba_corte_historico_excluye_pagos_posteriores(aplicacion, credito_id, reloj):
    assert pagar(aplicacion, credito_id).status_code == 201
    reloj["fecha"] = date(2026, 12, 2)
    assert pagar(aplicacion, credito_id, referencia="segundo").status_code == 201
    historico = consultar(aplicacion, credito_id, fecha_corte="2026-12-01")
    actual = consultar(aplicacion, credito_id)
    assert historico.status_code == actual.status_code == 200
    assert historico.json["resumen"]["capital_pendiente"] == "900.00"
    assert len(historico.json["pagos"]) == 1
    assert historico.json["conciliacion"]["saldo_capital_consistente"] is None
    assert actual.json["resumen"]["capital_pendiente"] == "800.00"


def prueba_cuotas_pagadas_se_distinguen_de_anticipos(aplicacion, reloj):
    identificador = crear_prestamo(aplicacion, tasa="0.24", plazo=2)
    with aplicacion.app_context():
        credito = base_datos.session.get(Credito, UUID(identificador))
        capital_primera = credito.cuotas[0].abono_capital
    assert pagar(aplicacion, identificador, monto=str(capital_primera)).status_code == 201
    respuesta = consultar(aplicacion, identificador)
    assert respuesta.status_code == 200
    assert respuesta.json["cuotas_pagadas"] == []
    assert respuesta.json["cuotas_pendientes"][0]["estado"] == "capital_anticipado"
    reloj["fecha"] = date(2027, 1, 1)
    respuesta = consultar(aplicacion, identificador)
    assert (
        Decimal(respuesta.json["cuotas_pendientes"][0]["pendiente_al_corte"]["interes_corriente"])
        > 0
    )


def prueba_cierre_anticipado_deja_todas_las_cuotas_pagadas(aplicacion):
    identificador = crear_prestamo(aplicacion, tasa="0.24", plazo=2)
    assert pagar(aplicacion, identificador, monto="1000.00").status_code == 201
    respuesta = consultar(aplicacion, identificador)
    assert respuesta.status_code == 200
    assert len(respuesta.json["cuotas_pagadas"]) == 2
    assert respuesta.json["cuotas_pendientes"] == []
    assert respuesta.json["resumen"]["total_pendiente"] == "0.00"
    assert respuesta.json["credito"]["estado_al_corte"] == "pagado"


def prueba_interes_contabilizado_no_se_duplica_en_extracto(aplicacion, reloj):
    identificador = crear_prestamo(aplicacion, tasa="0.24")
    reloj["fecha"] = date(2027, 1, 1)
    assert pagar(aplicacion, identificador, monto="5.00").status_code == 201
    respuesta = consultar(aplicacion, identificador)
    assert respuesta.status_code == 200, respuesta.json
    assert respuesta.json["resumen"]["intereses_corrientes_causados_no_cobrados"] == "15.00"
    assert respuesta.json["causacion"]["interes_corriente_contabilizado_pendiente"] == "15.00"
    assert respuesta.json["causacion"]["interes_corriente_por_contabilizar"] == "0.00"
    assert respuesta.json["causacion"]["requiere_contabilizacion"] is False


def prueba_corte_historico_excluye_causaciones_posteriores(aplicacion, reloj):
    identificador = crear_prestamo(aplicacion, tasa="0.24")
    reloj["fecha"] = date(2027, 1, 1)
    assert pagar(aplicacion, identificador, monto="5.00").status_code == 201
    respuesta = consultar(aplicacion, identificador, fecha_corte="2026-12-01")
    assert respuesta.status_code == 200
    assert respuesta.json["resumen"]["capital_pendiente"] == "1000.00"
    assert respuesta.json["resumen"]["intereses_corrientes_causados_no_cobrados"] == "0.00"
    assert respuesta.json["pagos"] == []


def prueba_mora_se_liquida_sin_cambiar_estado_guardado(aplicacion, reloj):
    identificador = crear_prestamo(aplicacion, tasa="0.24")
    reloj["fecha"] = date(2027, 1, 16)
    respuesta = consultar(aplicacion, identificador)
    assert respuesta.status_code == 200
    datos = respuesta.json
    assert datos["resumen"]["dias_mora"] == 15
    assert datos["resumen"]["mora_liquidada_total"] == "15.00"
    assert datos["resumen"]["intereses_mora_pendientes"] == "15.00"
    assert datos["resumen"]["intereses_corrientes_causados_no_cobrados"] == "20.00"
    assert datos["resumen"]["total_pendiente"] == "1035.00"
    assert datos["credito"]["estado_registrado"] == "desembolsado"
    assert datos["credito"]["estado_al_corte"] == "en_mora"


def prueba_extracto_muestra_desfase_materializado_sin_repararlo(aplicacion, credito_id):
    with aplicacion.app_context():
        credito = base_datos.session.get(Credito, UUID(credito_id))
        credito.saldo_capital = Decimal("900.00")
        base_datos.session.commit()
    respuesta = consultar(aplicacion, credito_id)
    assert respuesta.status_code == 200
    assert respuesta.json["resumen"]["capital_pendiente"] == "1000.00"
    assert respuesta.json["conciliacion"]["saldo_capital_consistente"] is False
    with aplicacion.app_context():
        assert base_datos.session.get(Credito, UUID(credito_id)).saldo_capital == Decimal("900.00")


def prueba_sin_certificacion_no_inventa_intereses(aplicacion, reloj):
    identificador = crear_prestamo(aplicacion, tasa="0.24")
    with aplicacion.app_context():
        tasa = base_datos.session.scalar(select(TasaUsura))
        tasa.vigente_hasta = date(2026, 12, 1)
        base_datos.session.commit()
    reloj["fecha"] = date(2026, 12, 2)
    respuesta = consultar(aplicacion, identificador)
    assert respuesta.status_code == 503
    assert respuesta.json["error"]["codigo"] == "TASA_USURA_NO_DISPONIBLE"


@pytest.mark.parametrize(
    "parametros",
    [{"fecha_corte": "2026-11-30"}, {"fecha_corte": "2026-12-02"}, {"fecha": "2026-12-01"}],
)
def prueba_corte_incompatible_devuelve_422(aplicacion, credito_id, parametros):
    assert consultar(aplicacion, credito_id, **parametros).status_code == 422


def prueba_credito_inexistente_devuelve_404(aplicacion):
    assert consultar(aplicacion, str(uuid4())).status_code == 404


def prueba_pago_simultaneo_no_mezcla_datos_del_extracto(aplicacion, credito_id):
    lectura = Event()
    continuar = Event()
    with aplicacion.app_context():
        motor = base_datos.engine

    def detener(conexion, cursor, sentencia, parametros, contexto, varios):
        if (
            current_thread().name.startswith("extracto")
            and "FROM creditos" in sentencia
            and not lectura.is_set()
        ):
            lectura.set()
            assert continuar.wait(timeout=5)

    event.listen(motor, "after_cursor_execute", detener)
    try:
        with ThreadPoolExecutor(max_workers=1, thread_name_prefix="extracto") as ejecutor:
            futuro = ejecutor.submit(consultar, aplicacion, credito_id)
            try:
                assert lectura.wait(timeout=5)
                pago = pagar(aplicacion, credito_id)
                assert pago.status_code == 201
            finally:
                continuar.set()
            anterior = futuro.result(timeout=5)
    finally:
        continuar.set()
        event.remove(motor, "after_cursor_execute", detener)
    assert anterior.status_code == 200, anterior.json
    assert anterior.json["resumen"]["capital_pendiente"] == "1000.00"
    assert anterior.json["pagos"] == []
    actual = consultar(aplicacion, credito_id)
    assert actual.status_code == 200
    assert actual.json["resumen"]["capital_pendiente"] == "900.00"
    assert len(actual.json["pagos"]) == 1


def prueba_cuota_pagada_incluye_detalle_de_capital_e_interes(aplicacion, reloj):
    identificador = crear_prestamo(aplicacion, tasa="0.24", plazo=2)
    reloj["fecha"] = date(2027, 1, 1)
    assert pagar(aplicacion, identificador, monto="515.05").status_code == 201
    respuesta = consultar(aplicacion, identificador)
    assert respuesta.status_code == 200, respuesta.json
    assert len(respuesta.json["cuotas_pagadas"]) == 1
    cuota = respuesta.json["cuotas_pagadas"][0]
    assert cuota["aplicado"]["capital"] == "495.05"
    assert cuota["aplicado"]["interes_corriente"] == "20.00"
    assert cuota["pendiente_al_corte"]["total"] == "0.00"
    assert {fila["concepto"] for fila in cuota["aplicaciones"]} == {"capital", "interes_corriente"}
    assert respuesta.json["resumen"]["capital_pendiente"] == "504.95"


def prueba_costas_generales_no_desaparecen_al_agrupar_cuotas(aplicacion, credito_id, reloj):
    with aplicacion.app_context(), base_datos.session.begin():
        asiento = registrar_asiento(
            base_datos.session,
            UUID(credito_id),
            "ajuste",
            "costas",
            date(2026, 12, 1),
            "Anticipo sintético de costas",
            [
                ("163705", Decimal("50.00"), Decimal("0.00")),
                ("111505", Decimal("0.00"), Decimal("50.00")),
            ],
        )
        base_datos.session.add(
            Cargo(
                credito_id=UUID(credito_id),
                cuota_id=None,
                asiento_id=asiento.id,
                concepto="costas_judiciales",
                referencia_origen="costas",
                importe=Decimal("50.00"),
                fecha_causacion=date(2026, 12, 1),
                fecha_exigibilidad=date(2026, 12, 1),
            )
        )
    reloj["fecha"] = date(2026, 12, 2)
    respuesta = consultar(aplicacion, credito_id)
    assert respuesta.status_code == 200
    assert respuesta.json["resumen"]["costas_pendientes"] == "50.00"
    assert respuesta.json["resumen"]["total_pendiente"] == "1050.00"
    assert respuesta.json["resumen"]["dias_mora"] == 1
    assert respuesta.json["resumen"]["intereses_mora_pendientes"] == "0.00"
    assert respuesta.json["cargos_generales"][0]["saldo"] == "50.00"


def prueba_historial_sin_causacion_se_muestra_como_pendiente_de_revision(
    aplicacion, reloj, monkeypatch
):
    identificador = crear_prestamo(aplicacion, tasa="0.24")
    reloj["fecha"] = date(2026, 12, 2)
    with monkeypatch.context() as falla:
        falla.setattr("aplicacion.servicios.pagos.causar_intereses", lambda *argumentos: 0)
        assert pagar(aplicacion, identificador).status_code == 201
    respuesta = consultar(aplicacion, identificador)
    assert respuesta.status_code == 200
    assert respuesta.json["causacion"]["historial_requiere_reparacion"] is True
    assert respuesta.json["causacion"]["interes_corriente_por_contabilizar"] == "0.65"
    with aplicacion.app_context():
        assert base_datos.session.scalar(select(func.count()).select_from(Cargo)) == 1
    nuevo = pagar(aplicacion, identificador, referencia="otro")
    assert nuevo.status_code == 409


def prueba_credito_sin_desembolso_no_emite_extracto_de_deuda(aplicacion):
    with aplicacion.app_context():
        cliente = base_datos.session.get(Cliente, CLIENTE_DEMO)
        credito = Credito(
            cliente_id=cliente.id,
            monto_solicitado=Decimal("1000.00"),
            tasa_original=Decimal("0"),
            tipo_tasa="EA",
            plazo_meses=1,
            modalidad_pago="cuota_fija",
        )
        base_datos.session.add(credito)
        base_datos.session.flush()
        identificador = str(credito.id)
        base_datos.session.commit()
    respuesta = consultar(aplicacion, identificador)
    assert respuesta.status_code == 409
    assert respuesta.json["error"]["codigo"] == "CREDITO_SIN_DESEMBOLSO"
