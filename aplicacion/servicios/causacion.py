from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal, localcontext

from sqlalchemy import select

from aplicacion.modelos import (
    AplicacionPago,
    Cargo,
    Credito,
    Cuota,
    EventoAuditoria,
    Pago,
    TasaUsura,
)
from aplicacion.servicios.contabilidad import (
    CUENTA_INGRESO_CORRIENTE,
    CUENTA_INGRESO_MORA,
    CUENTAS_INTERESES,
    registrar_asiento,
)
from aplicacion.servicios.errores import ErrorOperacion
from aplicacion.servicios.finanzas import calcular_interes_simple, limitar_tasas
from aplicacion.servicios.simulacion import convertir_tasas, redondear_importe


@dataclass(frozen=True)
class InteresDiario:
    cuota: Cuota
    fecha: date
    concepto: str
    importe: Decimal
    base: Decimal
    tasa: Decimal
    certificacion: TasaUsura

    @property
    def referencia(self) -> str:
        return f"{self.concepto}:{self.cuota.id}:{self.fecha.isoformat()}"


@dataclass(frozen=True)
class ProyeccionIntereses:
    cuotas: list[Cuota]
    cargos: list[Cargo]
    pagos: list[Pago]
    intereses: list[InteresDiario]


def registrar_interes(
    sesion,
    credito,
    cuota,
    dia,
    concepto,
    importe,
    existentes,
    ultima_fecha_pago,
    base,
    tasa,
    certificacion,
    *,
    referencia_asiento=None,
    id_cargo=None,
) -> int:
    referencia = f"{concepto}:{cuota.id}:{dia.isoformat()}"
    anterior = existentes.get(referencia)
    if anterior is not None:
        if anterior.importe != importe or anterior.cuota_id != cuota.id:
            raise ErrorOperacion(
                "Interest history requires reconciliation.", "HISTORIAL_INCONSISTENTE", 409
            )
        return 0
    if importe == 0:
        return 0
    if ultima_fecha_pago is not None and dia <= ultima_fecha_pago:
        raise ErrorOperacion(
            "Missing historical interest requires reconciliation.", "HISTORIAL_INCONSISTENTE", 409
        )
    ingreso = CUENTA_INGRESO_MORA if concepto == "interes_mora" else CUENTA_INGRESO_CORRIENTE
    asiento = registrar_asiento(
        sesion,
        credito.id,
        "causacion",
        referencia_asiento or referencia,
        dia,
        "Causación diaria de intereses",
        [
            (CUENTAS_INTERESES[credito.riesgo_evaluado], importe, Decimal("0.00")),
            (ingreso, Decimal("0.00"), importe),
        ],
    )
    cargo = Cargo(
        id=id_cargo,
        credito_id=credito.id,
        cuota_id=cuota.id,
        asiento_id=asiento.id,
        concepto=concepto,
        referencia_origen=referencia,
        fecha_causacion=dia,
        fecha_exigibilidad=dia if concepto == "interes_mora" else cuota.fecha_vencimiento,
        importe=importe,
    )
    sesion.add(cargo)
    sesion.flush()
    sesion.add(
        EventoAuditoria(
            credito_id=credito.id,
            entidad="cargos",
            identificador_entidad=str(cargo.id),
            accion="causar_intereses",
            actor="servicio",
            motivo="Reconocimiento diario de intereses",
            valores_nuevos={
                "referencia": referencia,
                "concepto": concepto,
                "importe": str(importe),
                "fecha": dia.isoformat(),
                "base_capital": str(base),
                "tasa_mensual": str(tasa),
                "certificacion_id": str(certificacion.id),
            },
        )
    )
    existentes[referencia] = cargo
    return 1


def proyectar_intereses(
    sesion,
    credito: Credito,
    hasta: date,
    *,
    historico: bool = False,
    bloquear_certificaciones: bool = False,
) -> ProyeccionIntereses:
    with localcontext() as contexto:
        contexto.prec = 50
        cuotas = sesion.scalars(
            select(Cuota).where(Cuota.credito_id == credito.id).order_by(Cuota.numero)
        ).all()
        consulta_cargos = select(Cargo).where(Cargo.credito_id == credito.id)
        if historico:
            consulta_cargos = consulta_cargos.where(Cargo.fecha_causacion <= hasta)
        cargos = sesion.scalars(consulta_cargos).all()
        capitales = [cargo for cargo in cargos if cargo.concepto == "capital"]
        por_cuota = {cargo.cuota_id: cargo for cargo in capitales}
        if (
            not cuotas
            or sum((cargo.importe for cargo in capitales), Decimal("0.00"))
            != credito.monto_aprobado
            or len(capitales) != len(cuotas)
            or len(por_cuota) != len(cuotas)
            or any(
                cuota.id not in por_cuota or por_cuota[cuota.id].importe != cuota.abono_capital
                for cuota in cuotas
            )
        ):
            raise ErrorOperacion(
                "Principal charges require reconciliation.", "SALDO_INCONSISTENTE", 409
            )
        consulta_pagos = select(Pago).where(Pago.credito_id == credito.id)
        if historico:
            consulta_pagos = consulta_pagos.where(Pago.fecha_pago <= hasta)
        pagos = sesion.scalars(consulta_pagos).all()
        ultima_fecha_pago = max((pago.fecha_pago for pago in pagos), default=None)
        if any(pago.fecha_pago < credito.fecha_desembolso for pago in pagos):
            raise ErrorOperacion(
                "Payment history predates disbursement.", "HISTORIAL_INCONSISTENTE", 409
            )
        if ultima_fecha_pago is not None and ultima_fecha_pago > hasta:
            raise ErrorOperacion(
                "Payment date precedes existing history.", "FECHA_PAGO_INVALIDA", 409
            )
        aplicaciones = sesion.execute(
            select(Pago.fecha_pago, AplicacionPago.cargo_id, AplicacionPago.importe_aplicado)
            .join(AplicacionPago, AplicacionPago.pago_id == Pago.id)
            .join(Cargo, Cargo.id == AplicacionPago.cargo_id)
            .where(
                Pago.credito_id == credito.id, Cargo.concepto == "capital", Pago.fecha_pago <= hasta
            )
            .order_by(Pago.fecha_pago, Pago.id)
        ).all()
        saldos = {cargo.id: cargo.importe for cargo in capitales}
        abonos_por_fecha = defaultdict(list)
        for fecha, cargo_id, importe in aplicaciones:
            abonos_por_fecha[fecha].append((cargo_id, importe))
        saldo_actual = sum(saldos.values(), Decimal("0.00")) - sum(
            (importe for _, _, importe in aplicaciones), Decimal("0.00")
        )
        if not historico and saldo_actual != credito.saldo_capital:
            raise ErrorOperacion(
                "Principal balance requires reconciliation.", "SALDO_INCONSISTENTE", 409
            )
        mensual, _ = convertir_tasas(credito.tasa_original, credito.tipo_tasa)
        consulta_certificaciones = (
            select(TasaUsura)
            .where(
                TasaUsura.modalidad_credito == "consumo_ordinario",
                TasaUsura.vigente_desde <= hasta,
                TasaUsura.vigente_hasta >= credito.fecha_desembolso,
            )
            .order_by(TasaUsura.vigente_desde)
        )
        if bloquear_certificaciones:
            consulta_certificaciones = consulta_certificaciones.with_for_update(read=True)
        certificaciones = sesion.scalars(consulta_certificaciones).all()
        acumulado_corriente = defaultdict(lambda: Decimal(0))
        acumulado_mora = defaultdict(lambda: Decimal(0))
        indice_periodo = 0
        calculos = []
        tasas_por_certificacion = {}
        dia = credito.fecha_desembolso
        while dia < hasta:
            dia += timedelta(days=1)
            for cargo_id, importe in abonos_por_fecha.get(dia - timedelta(days=1), []):
                saldos[cargo_id] -= importe
            while indice_periodo < len(cuotas) and cuotas[indice_periodo].fecha_vencimiento < dia:
                indice_periodo += 1
            if mensual == 0 or not any(saldo > 0 for saldo in saldos.values()):
                continue
            certificacion = next(
                (
                    tasa
                    for tasa in certificaciones
                    if tasa.vigente_desde <= dia <= tasa.vigente_hasta
                ),
                None,
            )
            if certificacion is None:
                raise ErrorOperacion(
                    "No applicable interest rate cap is configured.",
                    "TASA_USURA_NO_DISPONIBLE",
                    503,
                )
            if certificacion.id not in tasas_por_certificacion:
                tasas_por_certificacion[certificacion.id] = limitar_tasas(
                    mensual, certificacion.tasa_efectiva_anual
                )
            corriente, mora = tasas_por_certificacion[certificacion.id]
            if indice_periodo < len(cuotas):
                cuota = cuotas[indice_periodo]
                inicio = (
                    cuotas[indice_periodo - 1].fecha_vencimiento
                    if indice_periodo
                    else credito.fecha_desembolso
                )
                dias_periodo = (cuota.fecha_vencimiento - inicio).days
                base = sum(
                    (saldos[cargo.id] for cargo in capitales if cargo.fecha_exigibilidad >= dia),
                    Decimal("0.00"),
                )
                anterior = redondear_importe(acumulado_corriente[cuota.id])
                acumulado_corriente[cuota.id] += calcular_interes_simple(
                    base, corriente, 1, dias_periodo
                )
                importe = redondear_importe(acumulado_corriente[cuota.id]) - anterior
                calculos.append(
                    InteresDiario(
                        cuota, dia, "interes_corriente", importe, base, corriente, certificacion
                    )
                )
            for cuota in cuotas[:indice_periodo]:
                cargo = por_cuota[cuota.id]
                base = saldos[cargo.id]
                anterior = redondear_importe(acumulado_mora[cuota.id])
                acumulado_mora[cuota.id] += calcular_interes_simple(base, mora, 1)
                importe = redondear_importe(acumulado_mora[cuota.id]) - anterior
                calculos.append(
                    InteresDiario(cuota, dia, "interes_mora", importe, base, mora, certificacion)
                )
        return ProyeccionIntereses(cuotas, cargos, pagos, calculos)


def causar_intereses(sesion, credito: Credito, hasta: date) -> int:
    proyeccion = proyectar_intereses(sesion, credito, hasta, bloquear_certificaciones=True)
    existentes = {cargo.referencia_origen: cargo for cargo in proyeccion.cargos}
    ultima_fecha_pago = max((pago.fecha_pago for pago in proyeccion.pagos), default=None)
    nuevos = 0
    for calculo in proyeccion.intereses:
        nuevos += registrar_interes(
            sesion,
            credito,
            calculo.cuota,
            calculo.fecha,
            calculo.concepto,
            calculo.importe,
            existentes,
            ultima_fecha_pago,
            calculo.base,
            calculo.tasa,
            calculo.certificacion,
        )
    return nuevos
