from datetime import date
from decimal import Decimal

from sqlalchemy import select

from aplicacion.modelos import AsientoContable, CuentaContable, MovimientoContable
from aplicacion.servicios.errores import ErrorOperacion

CUENTA_BANCOS = "111505"
CUENTAS_CAPITAL = dict(
    zip("ABCDE", ("140805", "140810", "140815", "140820", "140825"), strict=True)
)

CUENTAS_INTERESES = dict(
    zip("ABCDE", ("160520", "160522", "160524", "160526", "160528"), strict=True)
)
CUENTAS_OTROS = dict(zip("ABCDE", ("163705", "163710", "163715", "163720", "163725"), strict=True))
CUENTA_INGRESO_CORRIENTE = "410204"
CUENTA_INGRESO_MORA = "410238"
CUENTA_EFECTIVO = "110505"


def cuenta_por_concepto(concepto: str, riesgo: str) -> str:
    if concepto == "capital":
        return CUENTAS_CAPITAL[riesgo]
    if concepto in ("interes_corriente", "interes_mora"):
        return CUENTAS_INTERESES[riesgo]
    return CUENTAS_OTROS[riesgo]


def registrar_asiento(
    sesion,
    credito_id,
    evento: str,
    referencia: str,
    fecha: date,
    descripcion: str,
    lineas: list[tuple[str, Decimal, Decimal]],
    *,
    asiento_revertido_id=None,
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
        asiento_revertido_id=asiento_revertido_id,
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
