from datetime import date
from decimal import Decimal, localcontext

from sqlalchemy import Numeric, func, select

from aplicacion.modelos import (
    AplicacionPago,
    Cargo,
    Cliente,
    Credito,
    Cuota,
    EventoAuditoria,
    TasaUsura,
)
from aplicacion.servicios.contabilidad import CUENTA_BANCOS, CUENTAS_CAPITAL, registrar_asiento
from aplicacion.servicios.errores import ErrorOperacion
from aplicacion.servicios.simulacion import ErrorSimulacion, convertir_tasas, simular_credito
from aplicacion.validaciones.creditos import SolicitudCredito

ESTADOS_ACTIVOS = ("desembolsado", "al_dia", "en_mora", "reestructurado")


def verificar_elegibilidad(sesion, cliente: Cliente, fecha) -> Decimal:
    if cliente.scoring <= 600:
        raise ErrorOperacion("Credit score must be greater than 600.", "SCORING_INSUFICIENTE")
    prestamos = sesion.scalars(
        select(Credito)
        .where(Credito.cliente_id == cliente.id)
        .order_by(Credito.id)
        .with_for_update()
    ).all()
    if any(prestamo.estado == "en_mora" for prestamo in prestamos):
        raise ErrorOperacion("Customer has overdue loans.", "CLIENTE_EN_MORA")
    identificadores = [prestamo.id for prestamo in prestamos]
    if not identificadores:
        return Decimal("0.00")
    aplicaciones = (
        select(AplicacionPago.cargo_id, func.sum(AplicacionPago.importe_aplicado).label("aplicado"))
        .group_by(AplicacionPago.cargo_id)
        .subquery()
    )
    vencido = sesion.scalar(
        select(Cargo.id)
        .outerjoin(aplicaciones, aplicaciones.c.cargo_id == Cargo.id)
        .where(
            Cargo.credito_id.in_(identificadores),
            Cargo.fecha_exigibilidad < fecha,
            Cargo.importe.cast(Numeric(18, 2)) > func.coalesce(aplicaciones.c.aplicado, 0),
        )
        .limit(1)
    )
    if vencido is not None:
        raise ErrorOperacion("Customer has overdue loans.", "CLIENTE_EN_MORA")
    activos = [
        prestamo.id
        for prestamo in prestamos
        if prestamo.estado in ESTADOS_ACTIVOS and prestamo.saldo_capital > 0
    ]
    cuotas = sesion.scalars(
        select(func.max(Cuota.valor_total))
        .where(Cuota.credito_id.in_(activos))
        .group_by(Cuota.credito_id)
    ).all()
    return sum(cuotas, Decimal("0.00"))


def crear_credito(sesion, solicitud: SolicitudCredito, limite: Decimal) -> dict:
    condiciones = solicitud.condiciones
    fecha = condiciones.fecha_desembolso
    with localcontext() as contexto, sesion.begin():
        contexto.prec = 50
        cliente = sesion.scalar(
            select(Cliente).where(Cliente.id == solicitud.cliente_id).with_for_update()
        )
        if cliente is None:
            raise ErrorOperacion("Customer not found.", "CLIENTE_NO_ENCONTRADO", 404)
        cuotas_internas = verificar_elegibilidad(sesion, cliente, fecha)
        certificacion = sesion.scalar(
            select(TasaUsura)
            .where(
                TasaUsura.modalidad_credito == "consumo_ordinario",
                TasaUsura.vigente_desde <= fecha,
                TasaUsura.vigente_hasta >= fecha,
            )
            .with_for_update(read=True)
        )
        if certificacion is None:
            raise ErrorOperacion(
                "No applicable interest rate cap is configured.", "TASA_USURA_NO_DISPONIBLE", 503
            )
        try:
            plan = simular_credito(condiciones)
        except ErrorSimulacion as error:
            raise ErrorOperacion(str(error), "SIMULACION_INVALIDA") from error
        _, efectiva_anual = convertir_tasas(condiciones.tasa, condiciones.tipo_tasa)
        if efectiva_anual > certificacion.tasa_efectiva_anual:
            raise ErrorOperacion(
                "Interest rate exceeds the applicable legal cap.", "TASA_EXCEDE_USURA"
            )
        cuota_maxima = max(cuota["valor_total"] for cuota in plan["cuotas"])
        obligaciones = cliente.otras_cuotas_mensuales + cuotas_internas
        capacidad = min(
            cliente.ingresos_mensuales * limite - obligaciones,
            cliente.ingresos_mensuales - cliente.gastos_mensuales - obligaciones,
        )
        if cuota_maxima > capacidad:
            raise ErrorOperacion("Insufficient repayment capacity.", "CAPACIDAD_INSUFICIENTE")
        credito = Credito(
            cliente_id=cliente.id,
            tasa_usura_id=certificacion.id,
            monto_solicitado=solicitud.monto_solicitado,
            monto_aprobado=condiciones.monto,
            tasa_original=condiciones.tasa,
            tipo_tasa=condiciones.tipo_tasa,
            plazo_meses=condiciones.plazo_meses,
            modalidad_pago=condiciones.modalidad_pago,
            estado="desembolsado",
            fecha_solicitud=fecha,
            fecha_aprobacion=fecha,
            fecha_desembolso=fecha,
            saldo_capital=condiciones.monto,
            scoring_evaluado=cliente.scoring,
            riesgo_evaluado=cliente.categoria_riesgo,
            ingresos_evaluados=cliente.ingresos_mensuales,
            gastos_evaluados=cliente.gastos_mensuales,
            otras_cuotas_evaluadas=cliente.otras_cuotas_mensuales,
            limite_endeudamiento=limite,
        )
        sesion.add(credito)
        sesion.flush()
        cuotas = []
        for fila in plan["cuotas"]:
            cuotas.append(
                Cuota(
                    credito_id=credito.id,
                    numero=fila["numero_cuota"],
                    fecha_vencimiento=date.fromisoformat(fila["fecha_vencimiento"]),
                    abono_capital=fila["abono_capital"],
                    interes_corriente=fila["interes_corriente"],
                    seguro_vida=fila["seguro_vida"],
                    otros_conceptos=fila["otros_conceptos"],
                    saldo_capital_proyectado=fila["saldo_capital"],
                )
            )
        sesion.add_all(cuotas)
        sesion.flush()
        codigo_capital = CUENTAS_CAPITAL[cliente.categoria_riesgo]
        asiento = registrar_asiento(
            sesion,
            credito.id,
            "desembolso",
            f"desembolso:{credito.id}",
            fecha,
            "Desembolso de crédito de consumo",
            [
                (codigo_capital, condiciones.monto, Decimal("0.00")),
                (CUENTA_BANCOS, Decimal("0.00"), condiciones.monto),
            ],
        )
        for cuota in cuotas:
            sesion.add(
                Cargo(
                    credito_id=credito.id,
                    cuota_id=cuota.id,
                    asiento_id=asiento.id,
                    concepto="capital",
                    referencia_origen=f"capital:{cuota.id}",
                    fecha_causacion=fecha,
                    fecha_exigibilidad=cuota.fecha_vencimiento,
                    importe=cuota.abono_capital,
                )
            )
        sesion.add(
            EventoAuditoria(
                credito_id=credito.id,
                entidad="creditos",
                identificador_entidad=str(credito.id),
                accion="desembolsar",
                actor="api",
                motivo="Crédito creado tras validar elegibilidad y tasa",
                valores_nuevos={
                    "monto_aprobado": str(condiciones.monto),
                    "tasa_usura_id": str(certificacion.id),
                    "limite_endeudamiento": str(limite),
                    "cuota_maxima": str(cuota_maxima),
                    "cuotas_internas_evaluadas": str(cuotas_internas),
                },
            )
        )
        resultado = {
            "credito": {
                "id": str(credito.id),
                "cliente_id": str(cliente.id),
                "estado": credito.estado,
                "monto_solicitado": credito.monto_solicitado,
                "monto_aprobado": credito.monto_aprobado,
                "saldo_capital": credito.saldo_capital,
                "fecha_desembolso": fecha.isoformat(),
                "tipo_tasa": credito.tipo_tasa,
                "tasa_original": credito.tasa_original,
                "tasa_efectiva_anual": credito.tasa_efectiva_anual,
                "tasa_usura_aplicable": certificacion.tasa_efectiva_anual,
                "plazo_meses": credito.plazo_meses,
                "modalidad_pago": credito.modalidad_pago,
            },
            "plan_pagos": plan["cuotas"],
            "totales": plan["totales"],
            "asiento_desembolso": {
                "id": str(asiento.id),
                "estado": asiento.estado,
                "total_debito": condiciones.monto,
                "total_credito": condiciones.monto,
                "movimientos": [
                    {
                        "codigo_cuenta": codigo_capital,
                        "debito": condiciones.monto,
                        "credito": "0.00",
                    },
                    {
                        "codigo_cuenta": CUENTA_BANCOS,
                        "debito": "0.00",
                        "credito": condiciones.monto,
                    },
                ],
            },
        }
    return resultado


def bloquear_credito(sesion, identificador) -> Credito:
    cliente_id = sesion.scalar(select(Credito.cliente_id).where(Credito.id == identificador))
    if cliente_id is None:
        raise ErrorOperacion("Loan not found.", "CREDITO_NO_ENCONTRADO", 404)
    sesion.execute(select(Cliente.id).where(Cliente.id == cliente_id).with_for_update())
    credito = sesion.scalar(select(Credito).where(Credito.id == identificador).with_for_update())
    if credito.cliente_id != cliente_id:
        raise ErrorOperacion(
            "Loan ownership changed; retry the operation.", "CREDITO_MODIFICADO", 409
        )
    return credito
