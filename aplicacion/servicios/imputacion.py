from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from uuid import UUID

from aplicacion.servicios.errores import ErrorOperacion

PRIORIDAD_CONCEPTO = {
    "costas_judiciales": 1,
    "seguro": 2,
    "interes_mora": 3,
    "interes_corriente": 4,
    "capital": 5,
}


@dataclass(frozen=True)
class SaldoCargo:
    cargo_id: UUID
    cuota_id: UUID | None
    concepto: str
    fecha_exigibilidad: date
    saldo: Decimal


def distribuir_pago(monto: Decimal, cargos: list[SaldoCargo]) -> list[tuple[SaldoCargo, Decimal]]:
    if monto > sum((cargo.saldo for cargo in cargos), Decimal("0.00")):
        raise ErrorOperacion("Payment exceeds outstanding debt.", "PAGO_EXCEDE_DEUDA")
    ordenados = sorted(
        cargos,
        key=lambda cargo: (
            PRIORIDAD_CONCEPTO[cargo.concepto],
            cargo.fecha_exigibilidad,
            str(cargo.cargo_id),
        ),
    )
    pendiente = monto
    aplicaciones = []
    for cargo in ordenados:
        aplicado = min(pendiente, cargo.saldo)
        if aplicado > 0:
            aplicaciones.append((cargo, aplicado))
            pendiente -= aplicado
        if pendiente == 0:
            break
    return aplicaciones
