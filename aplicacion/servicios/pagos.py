from collections import defaultdict
from datetime import date
from decimal import Decimal, localcontext
from uuid import UUID

from sqlalchemy import select

from aplicacion.modelos import AplicacionPago, EventoAuditoria, Pago
from aplicacion.servicios.causacion import causar_intereses
from aplicacion.servicios.contabilidad import CUENTA_BANCOS, cuenta_por_concepto, registrar_asiento
from aplicacion.servicios.creditos import ESTADOS_ACTIVOS, bloquear_credito
from aplicacion.servicios.errores import ErrorOperacion
from aplicacion.servicios.idempotencia import bloquear_referencia, obtener_huella
from aplicacion.servicios.imputacion import distribuir_pago
from aplicacion.servicios.saldos import consultar_saldos
from aplicacion.validaciones.pagos import SolicitudPago


def recuperar_respuesta(sesion, pago: Pago, huella: str) -> dict:
    if pago.huella_solicitud != huella:
        raise ErrorOperacion(
            "Payment reference was used with different data.", "REFERENCIA_EN_CONFLICTO", 409
        )
    auditoria = sesion.scalar(
        select(EventoAuditoria).where(
            EventoAuditoria.entidad == "pagos",
            EventoAuditoria.identificador_entidad == str(pago.id),
            EventoAuditoria.accion == "registrar_pago",
        )
    )
    if auditoria is None:
        raise ErrorOperacion(
            "Original payment response is unavailable.", "IDEMPOTENCIA_NO_DISPONIBLE", 409
        )
    return auditoria.valores_nuevos["respuesta"]


def registrar_pago(
    sesion,
    credito_id: UUID,
    solicitud: SolicitudPago,
    fecha_operacion: date,
) -> tuple[dict, bool]:
    with localcontext() as contexto, sesion.begin():
        contexto.prec = 50
        bloquear_referencia(sesion, solicitud)
        anterior = sesion.scalar(
            select(Pago).where(
                Pago.medio_pago == solicitud.medio_pago,
                Pago.referencia_pago == solicitud.referencia_pago,
            )
        )
        fecha = solicitud.fecha_pago or (anterior.fecha_pago if anterior else fecha_operacion)
        huella = obtener_huella(credito_id, solicitud, fecha)
        if anterior is not None:
            return recuperar_respuesta(sesion, anterior, huella), True
        credito = bloquear_credito(sesion, credito_id)
        if credito.estado not in ESTADOS_ACTIVOS or credito.fecha_desembolso is None:
            raise ErrorOperacion(
                "Loan cannot receive payments in its current state.", "ESTADO_NO_ADMITE_PAGO", 409
            )
        if fecha != fecha_operacion or fecha < credito.fecha_desembolso:
            raise ErrorOperacion(
                "New payments must use today's business date.", "FECHA_PAGO_INVALIDA"
            )
        causar_intereses(sesion, credito, fecha)
        saldos = consultar_saldos(sesion, credito.id, fecha)
        if any(cargo.saldo < 0 for cargo in saldos):
            raise ErrorOperacion(
                "Charge balances require reconciliation.", "SALDO_INCONSISTENTE", 409
            )
        aplicaciones = distribuir_pago(solicitud.monto, saldos)
        por_cuenta = defaultdict(lambda: Decimal("0.00"))
        for cargo, importe in aplicaciones:
            por_cuenta[cuenta_por_concepto(cargo.concepto, credito.riesgo_evaluado)] += importe
        lineas = [(CUENTA_BANCOS, solicitud.monto, Decimal("0.00"))]
        lineas.extend(
            (cuenta, Decimal("0.00"), importe) for cuenta, importe in sorted(por_cuenta.items())
        )
        asiento = registrar_asiento(
            sesion,
            credito.id,
            "recaudo",
            f"{solicitud.medio_pago}:{solicitud.referencia_pago}",
            fecha,
            "Recaudo de crédito de consumo",
            lineas,
        )
        pago = Pago(
            credito_id=credito.id,
            asiento_id=asiento.id,
            fecha_pago=fecha,
            monto=solicitud.monto,
            medio_pago=solicitud.medio_pago,
            referencia_pago=solicitud.referencia_pago,
            huella_solicitud=huella,
        )
        sesion.add(pago)
        sesion.flush()
        for cargo, importe in aplicaciones:
            sesion.add(
                AplicacionPago(
                    pago_id=pago.id,
                    cargo_id=cargo.cargo_id,
                    credito_id=credito.id,
                    importe_aplicado=importe,
                )
            )
        sesion.flush()
        pendientes = consultar_saldos(sesion, credito.id, fecha)
        credito.saldo_capital = sum(
            (cargo.saldo for cargo in pendientes if cargo.concepto == "capital"), Decimal("0.00")
        )
        if not any(cargo.saldo > 0 for cargo in pendientes):
            credito.estado = "pagado"
        elif any(cargo.saldo > 0 and cargo.fecha_exigibilidad < fecha for cargo in pendientes):
            credito.estado = "en_mora"
        else:
            credito.estado = "al_dia"
        respuesta = {
            "pago": {
                "id": str(pago.id),
                "credito_id": str(credito.id),
                "fecha_pago": fecha.isoformat(),
                "monto": str(pago.monto),
                "medio_pago": pago.medio_pago,
                "referencia_pago": pago.referencia_pago,
            },
            "aplicaciones": [
                {
                    "cargo_id": str(cargo.cargo_id),
                    "cuota_id": str(cargo.cuota_id) if cargo.cuota_id else None,
                    "concepto": cargo.concepto,
                    "importe_aplicado": str(importe),
                }
                for cargo, importe in aplicaciones
            ],
            "credito": {
                "id": str(credito.id),
                "estado": credito.estado,
                "saldo_capital": str(credito.saldo_capital),
            },
            "asiento_recaudo": {
                "id": str(asiento.id),
                "estado": asiento.estado,
                "total_debito": str(solicitud.monto),
                "total_credito": str(solicitud.monto),
                "movimientos": [
                    {"codigo_cuenta": cuenta, "debito": str(debito), "credito": str(haber)}
                    for cuenta, debito, haber in lineas
                ],
            },
        }
        sesion.add(
            EventoAuditoria(
                credito_id=credito.id,
                entidad="pagos",
                identificador_entidad=str(pago.id),
                accion="registrar_pago",
                actor="api",
                motivo="Aplicación transaccional de pago",
                valores_nuevos={"respuesta": respuesta, "huella_solicitud": huella},
            )
        )
    return respuesta, False
