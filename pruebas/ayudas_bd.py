from decimal import Decimal
from uuid import uuid4


def preparar_credito(conexion):
    cliente = conexion.execute(
        "INSERT INTO clientes(tipo_documento,numero_documento,nombre,ciudad,correo,"
        "scoring,categoria_riesgo,ingresos_mensuales) "
        "VALUES ('CC',%s,'Cliente de prueba','Bogota','prueba@example.invalid',700,'A',5000000) "
        "RETURNING id",
        (uuid4().hex[:20],),
    ).fetchone()[0]
    tasa = conexion.execute(
        "SELECT id FROM tasas_usura WHERE modalidad_credito = 'consumo_prueba'"
    ).fetchone()
    if tasa is None:
        tasa = conexion.execute(
            "INSERT INTO tasas_usura(modalidad_credito,vigente_desde,vigente_hasta,"
            "tasa_efectiva_anual,fuente,referencia_certificacion) "
            "VALUES ('consumo_prueba','2026-03-01','2026-03-31',0.30,"
            "'dato de prueba, no certificacion vigente','prueba') RETURNING id"
        ).fetchone()
    credito = conexion.execute(
        "INSERT INTO creditos(cliente_id,tasa_usura_id,monto_solicitado,monto_aprobado,"
        "tasa_original,tipo_tasa,plazo_meses,modalidad_pago,estado,fecha_solicitud,"
        "fecha_aprobacion,fecha_desembolso,saldo_capital,scoring_evaluado,riesgo_evaluado,"
        "ingresos_evaluados,gastos_evaluados,otras_cuotas_evaluadas,limite_endeudamiento) "
        "VALUES (%s,%s,100,100,0,'EA',1,'cuota_fija','al_dia','2026-03-01',"
        "'2026-03-01','2026-03-01',100,700,'A',5000000,1000000,0,0.35) RETURNING id",
        (cliente, tasa[0]),
    ).fetchone()[0]
    cuota = conexion.execute(
        "INSERT INTO cuotas(credito_id,numero,fecha_vencimiento,abono_capital,"
        "saldo_capital_proyectado) VALUES (%s,1,'2026-04-01',100,0) RETURNING id",
        (credito,),
    ).fetchone()[0]
    return credito, cuota


def crear_asiento(
    conexion, credito, monto="100.00", evento="desembolso", confirmar=True, haber=None
):
    identificador = conexion.execute(
        "INSERT INTO asientos_contables(credito_id,tipo_evento,referencia_origen,"
        "fecha_contable,descripcion) VALUES (%s,%s,%s,'2026-03-01','Operacion de prueba') "
        "RETURNING id",
        (credito, evento, uuid4().hex),
    ).fetchone()[0]
    conexion.execute(
        "INSERT INTO movimientos_contables(asiento_id,codigo_cuenta,debito,credito) "
        "VALUES (%s,'PRUEBA_CARTERA',%s,0),(%s,'PRUEBA_CAJA',0,%s)",
        (identificador, Decimal(monto), identificador, Decimal(haber or monto)),
    )
    if confirmar:
        conexion.execute(
            "UPDATE asientos_contables SET estado='confirmado' WHERE id=%s", (identificador,)
        )
    return identificador


def crear_cargo(conexion, credito, cuota, monto="100.00"):
    asiento = crear_asiento(conexion, credito, monto)
    return conexion.execute(
        "INSERT INTO cargos(credito_id,cuota_id,asiento_id,concepto,referencia_origen,"
        "fecha_causacion,fecha_exigibilidad,importe) "
        "VALUES (%s,%s,%s,'capital',%s,'2026-03-01','2026-04-01',%s) RETURNING id",
        (credito, cuota, asiento, uuid4().hex, Decimal(monto)),
    ).fetchone()[0]


def registrar_pago(
    conexion, credito, cargo, monto="40.00", aplicado=None, referencia=None, evento="recaudo"
):
    asiento = crear_asiento(conexion, credito, monto, evento)
    pago = conexion.execute(
        "INSERT INTO pagos(credito_id,asiento_id,fecha_pago,monto,medio_pago,referencia_pago,"
        "huella_solicitud) VALUES (%s,%s,'2026-04-01',%s,'PSE',%s,%s) RETURNING id",
        (credito, asiento, Decimal(monto), referencia or uuid4().hex, "a" * 64),
    ).fetchone()[0]
    conexion.execute(
        "INSERT INTO aplicaciones_pago(pago_id,cargo_id,credito_id,importe_aplicado) "
        "VALUES (%s,%s,%s,%s)",
        (pago, cargo, credito, Decimal(aplicado or monto)),
    )
    return pago
