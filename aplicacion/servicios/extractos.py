from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, localcontext
from uuid import UUID

from sqlalchemy import select, text

from aplicacion.modelos import AplicacionPago, Credito, Pago
from aplicacion.servicios.causacion import proyectar_intereses
from aplicacion.servicios.errores import ErrorOperacion
from aplicacion.servicios.imputacion import PRIORIDAD_CONCEPTO


@dataclass(frozen=True)
class CargoExtracto:
    cargo_id: UUID | None
    cuota_id: UUID | None
    concepto: str
    fecha_exigibilidad: date
    importe: Decimal
    aplicado: Decimal
    contabilizado: bool

    @property
    def saldo(self) -> Decimal:
        return self.importe - self.aplicado


def sumar_conceptos(cargos: list[CargoExtracto], atributo: str) -> dict:
    resultado = {concepto: Decimal("0.00") for concepto in PRIORIDAD_CONCEPTO}
    for cargo in cargos:
        resultado[cargo.concepto] += getattr(cargo, atributo)
    resultado["total"] = sum(resultado.values(), Decimal("0.00"))
    return resultado


def dias_mora(cargos: list[CargoExtracto], fecha: date) -> int:
    return max(
        (
            (fecha - cargo.fecha_exigibilidad).days
            for cargo in cargos
            if cargo.saldo > 0 and cargo.fecha_exigibilidad < fecha
        ),
        default=0,
    )


def resumir_cuota(cuota, cargos, aplicaciones, fecha: date, liquidado: bool) -> dict:
    pendientes = sumar_conceptos(cargos, "saldo")
    aplicado = sumar_conceptos(cargos, "aplicado")
    if pendientes["total"] == 0 and (cuota.fecha_vencimiento <= fecha or liquidado):
        estado = "pagada"
    elif pendientes["total"] == 0:
        estado = "capital_anticipado"
    elif aplicado["total"] > 0:
        estado = "parcial"
    else:
        estado = "pendiente"
    return {
        "id": str(cuota.id),
        "numero": cuota.numero,
        "fecha_vencimiento": cuota.fecha_vencimiento.isoformat(),
        "estado": estado,
        "dias_mora": dias_mora(cargos, fecha),
        "programado": {
            "capital": cuota.abono_capital,
            "interes_corriente": cuota.interes_corriente,
            "seguro": cuota.seguro_vida,
            "otros_conceptos": cuota.otros_conceptos,
            "total": cuota.valor_total,
            "saldo_capital_proyectado": cuota.saldo_capital_proyectado,
        },
        "generado_al_corte": sumar_conceptos(cargos, "importe"),
        "aplicado": aplicado,
        "pendiente_al_corte": pendientes,
        "aplicaciones": aplicaciones,
    }


def generar_extracto(sesion, credito_id: UUID, fecha_corte: date, fecha_actual: date) -> dict:
    with localcontext() as contexto, sesion.begin():
        contexto.prec = 50
        sesion.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY"))
        credito = sesion.get(Credito, credito_id)
        if credito is None:
            raise ErrorOperacion("Loan not found.", "CREDITO_NO_ENCONTRADO", 404)
        if credito.fecha_desembolso is None:
            raise ErrorOperacion("Loan has not been disbursed.", "CREDITO_SIN_DESEMBOLSO", 409)
        if fecha_corte < credito.fecha_desembolso:
            raise ErrorOperacion("Statement date precedes disbursement.", "FECHA_CORTE_INVALIDA")
        proyeccion = proyectar_intereses(sesion, credito, fecha_corte, historico=True)
        aplicaciones = sesion.scalars(
            select(AplicacionPago)
            .join(Pago, Pago.id == AplicacionPago.pago_id)
            .where(AplicacionPago.credito_id == credito.id, Pago.fecha_pago <= fecha_corte)
            .order_by(Pago.fecha_pago, Pago.registrado_en, AplicacionPago.cargo_id)
        ).all()
        aplicado_por_cargo = defaultdict(lambda: Decimal("0.00"))
        por_pago = defaultdict(list)
        por_cuota = defaultdict(list)
        cargos_originales = {cargo.id: cargo for cargo in proyeccion.cargos}
        pagos_originales = {pago.id: pago for pago in proyeccion.pagos}
        for aplicacion in aplicaciones:
            cargo = cargos_originales.get(aplicacion.cargo_id)
            if cargo is None:
                raise ErrorOperacion(
                    "Payment references a charge outside the statement period.",
                    "HISTORIAL_INCONSISTENTE",
                    409,
                )
            aplicado_por_cargo[cargo.id] += aplicacion.importe_aplicado
            detalle = {
                "cargo_id": str(cargo.id),
                "cuota_id": str(cargo.cuota_id) if cargo.cuota_id else None,
                "concepto": cargo.concepto,
                "importe_aplicado": aplicacion.importe_aplicado,
            }
            por_pago[aplicacion.pago_id].append(detalle)
            por_cuota[cargo.cuota_id].append(
                {
                    **detalle,
                    "pago_id": str(aplicacion.pago_id),
                    "fecha_pago": pagos_originales[aplicacion.pago_id].fecha_pago.isoformat(),
                }
            )
        detalles = [
            CargoExtracto(
                cargo.id,
                cargo.cuota_id,
                cargo.concepto,
                cargo.fecha_exigibilidad,
                cargo.importe,
                aplicado_por_cargo[cargo.id],
                True,
            )
            for cargo in proyeccion.cargos
        ]
        if any(cargo.saldo < 0 for cargo in detalles):
            raise ErrorOperacion(
                "Charge balances require reconciliation.", "SALDO_INCONSISTENTE", 409
            )
        existentes = {cargo.referencia_origen: cargo for cargo in proyeccion.cargos}
        referencias_calculadas = set()
        requiere_reparacion = False
        ultima_fecha_pago = max((pago.fecha_pago for pago in proyeccion.pagos), default=None)
        for calculo in proyeccion.intereses:
            referencias_calculadas.add(calculo.referencia)
            anterior = existentes.get(calculo.referencia)
            if anterior is not None:
                if (
                    anterior.importe != calculo.importe
                    or anterior.cuota_id != calculo.cuota.id
                    or anterior.concepto != calculo.concepto
                ):
                    raise ErrorOperacion(
                        "Interest history requires reconciliation.", "HISTORIAL_INCONSISTENTE", 409
                    )
            elif calculo.importe > 0:
                detalles.append(
                    CargoExtracto(
                        None,
                        calculo.cuota.id,
                        calculo.concepto,
                        calculo.fecha
                        if calculo.concepto == "interes_mora"
                        else calculo.cuota.fecha_vencimiento,
                        calculo.importe,
                        Decimal("0.00"),
                        False,
                    )
                )
                if ultima_fecha_pago is not None and calculo.fecha <= ultima_fecha_pago:
                    requiere_reparacion = True
        if any(
            cargo.referencia_origen.startswith(("interes_corriente:", "interes_mora:"))
            and cargo.referencia_origen not in referencias_calculadas
            for cargo in proyeccion.cargos
        ):
            raise ErrorOperacion(
                "Interest history requires reconciliation.", "HISTORIAL_INCONSISTENTE", 409
            )
        pendientes = sumar_conceptos(detalles, "saldo")
        contabilizados = sumar_conceptos(
            [cargo for cargo in detalles if cargo.contabilizado], "saldo"
        )
        proyectados = sumar_conceptos(
            [cargo for cargo in detalles if not cargo.contabilizado], "saldo"
        )
        dias = dias_mora(detalles, fecha_corte)
        liquidado = pendientes["total"] == 0
        estado = "pagado" if liquidado else "en_mora" if dias > 0 else "al_dia"
        cuotas_pagadas = []
        cuotas_pendientes = []
        for cuota in proyeccion.cuotas:
            detalle = resumir_cuota(
                cuota,
                [cargo for cargo in detalles if cargo.cuota_id == cuota.id],
                por_cuota[cuota.id],
                fecha_corte,
                liquidado,
            )
            (cuotas_pagadas if detalle["estado"] == "pagada" else cuotas_pendientes).append(detalle)
        return {
            "fecha_corte": fecha_corte.isoformat(),
            "credito": {
                "id": str(credito.id),
                "cliente_id": str(credito.cliente_id),
                "monto_solicitado": credito.monto_solicitado,
                "monto_aprobado": credito.monto_aprobado,
                "fecha_desembolso": credito.fecha_desembolso.isoformat(),
                "tipo_tasa": credito.tipo_tasa,
                "tasa_original": credito.tasa_original,
                "tasa_efectiva_anual": credito.tasa_efectiva_anual,
                "plazo_meses": credito.plazo_meses,
                "modalidad_pago": credito.modalidad_pago,
                "saldo_capital": pendientes["capital"],
                "estado_registrado": credito.estado,
                "estado_al_corte": estado,
            },
            "resumen": {
                "capital_pendiente": pendientes["capital"],
                "intereses_corrientes_causados_no_cobrados": pendientes["interes_corriente"],
                "intereses_mora_pendientes": pendientes["interes_mora"],
                "seguros_pendientes": pendientes["seguro"],
                "costas_pendientes": pendientes["costas_judiciales"],
                "total_pendiente": pendientes["total"],
                "total_vencido": sum(
                    (cargo.saldo for cargo in detalles if cargo.fecha_exigibilidad < fecha_corte),
                    Decimal("0.00"),
                ),
                "dias_mora": dias,
                "mora_liquidada_total": sum(
                    (cargo.importe for cargo in detalles if cargo.concepto == "interes_mora"),
                    Decimal("0.00"),
                ),
            },
            "causacion": {
                "interes_corriente_contabilizado_pendiente": contabilizados["interes_corriente"],
                "interes_corriente_por_contabilizar": proyectados["interes_corriente"],
                "interes_mora_contabilizado_pendiente": contabilizados["interes_mora"],
                "interes_mora_por_contabilizar": proyectados["interes_mora"],
                "requiere_contabilizacion": any(not cargo.contabilizado for cargo in detalles),
                "historial_requiere_reparacion": requiere_reparacion,
            },
            "cuotas_pagadas": cuotas_pagadas,
            "cuotas_pendientes": cuotas_pendientes,
            "pagos": [
                {
                    "id": str(pago.id),
                    "fecha_pago": pago.fecha_pago.isoformat(),
                    "monto": pago.monto,
                    "medio_pago": pago.medio_pago,
                    "referencia_pago": pago.referencia_pago,
                    "asiento_id": str(pago.asiento_id),
                    "aplicaciones": por_pago[pago.id],
                }
                for pago in sorted(
                    proyeccion.pagos,
                    key=lambda pago: (pago.fecha_pago, pago.registrado_en, str(pago.id)),
                )
            ],
            "cargos_generales": [
                {
                    "id": str(cargo.cargo_id),
                    "concepto": cargo.concepto,
                    "fecha_exigibilidad": cargo.fecha_exigibilidad.isoformat(),
                    "importe": cargo.importe,
                    "aplicado": cargo.aplicado,
                    "saldo": cargo.saldo,
                }
                for cargo in detalles
                if cargo.cuota_id is None
            ],
            "conciliacion": {
                "saldo_capital_materializado": credito.saldo_capital
                if fecha_corte == fecha_actual
                else None,
                "saldo_capital_consistente": credito.saldo_capital == pendientes["capital"]
                if fecha_corte == fecha_actual
                else None,
            },
        }
