from sqlalchemy import func, select

from aplicacion.modelos import AplicacionPago, Cargo, Pago
from aplicacion.servicios.imputacion import SaldoCargo


def consultar_saldos(sesion, credito_id, fecha_corte=None) -> list[SaldoCargo]:
    consulta = select(
        AplicacionPago.cargo_id, func.sum(AplicacionPago.importe_aplicado).label("aplicado")
    ).join(Pago, Pago.id == AplicacionPago.pago_id)
    if fecha_corte is not None:
        consulta = consulta.where(Pago.fecha_pago <= fecha_corte)
    aplicado = consulta.group_by(AplicacionPago.cargo_id).subquery()
    consulta = (
        select(Cargo, func.coalesce(aplicado.c.aplicado, 0))
        .outerjoin(aplicado, aplicado.c.cargo_id == Cargo.id)
        .where(Cargo.credito_id == credito_id)
    )
    if fecha_corte is not None:
        consulta = consulta.where(Cargo.fecha_causacion <= fecha_corte)
    filas = sesion.execute(consulta.order_by(Cargo.id).with_for_update(of=Cargo)).all()
    return [
        SaldoCargo(
            cargo.id,
            cargo.cuota_id,
            cargo.concepto,
            cargo.fecha_exigibilidad,
            cargo.importe - importe_aplicado,
        )
        for cargo, importe_aplicado in filas
    ]
