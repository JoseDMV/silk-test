from datetime import date
from decimal import Decimal

from sqlalchemy import select

from aplicacion.modelos import AsientoContable, CuentaContable, MovimientoContable
from aplicacion.servicios.errores import ErrorOperacion

CUENTA_BANCOS = "111505"
CUENTAS_CAPITAL = dict(
    zip("ABCDE", ("140805", "140810", "140815", "140820", "140825"), strict=True)
)


def registrar_asiento(
    sesion,
    credito_id,
    evento: str,
    referencia: str,
    fecha: date,
    descripcion: str,
    lineas: list[tuple[str, Decimal, Decimal]],
) -> AsientoContable:
    total_debito = sum((debito for _, debito, _ in lineas), Decimal("0.00"))
    total_credito = sum((credito for _, _, credito in lineas), Decimal("0.00"))
    if len(lineas) < 2 or total_debito <= 0 or total_debito != total_credito:
        raise ErrorOperacion("Unbalanced accounting entry.", "CONTABILIDAD_INVALIDA", 500)
    codigos = {codigo for codigo, _, _ in lineas}
    cuentas = sesion.scalars(
        select(CuentaContable)
        .where(CuentaContable.codigo.in_(codigos))
        .order_by(CuentaContable.codigo)
        .with_for_update(read=True)
    ).all()
    if {cuenta.codigo for cuenta in cuentas if cuenta.permite_movimiento} != codigos:
        raise ErrorOperacion("Accounting catalog is not configured.", "CATALOGO_NO_DISPONIBLE", 503)
    asiento = AsientoContable(
        credito_id=credito_id,
        tipo_evento=evento,
        referencia_origen=referencia,
        fecha_contable=fecha,
        descripcion=descripcion,
    )
    sesion.add(asiento)
    sesion.flush()
    for codigo, debito, credito in lineas:
        asiento.movimientos.append(
            MovimientoContable(
                codigo_cuenta=codigo, debito=debito, credito=credito, descripcion=descripcion
            )
        )
    sesion.flush()
    asiento.estado = "confirmado"
    sesion.flush()
    return asiento
