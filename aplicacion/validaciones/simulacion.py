from datetime import date, datetime
from decimal import Decimal, InvalidOperation, localcontext
from zoneinfo import ZoneInfo

from aplicacion.errores import ErrorAplicacion
from aplicacion.servicios.simulacion import MAXIMA_TASA, MAXIMO_IMPORTE, DatosSimulacion

CAMPOS_OBLIGATORIOS = {"monto", "tasa", "tipo_tasa", "plazo_meses", "modalidad_pago"}


def rechazar_datos(mensaje: str):
    raise ErrorAplicacion(mensaje, "DATOS_INVALIDOS", 422)


def validar_decimal(valor, campo: str, decimales: int, maximo: Decimal) -> Decimal:
    if isinstance(valor, bool) or not isinstance(valor, str | int | Decimal):
        rechazar_datos(f"Field '{campo}' must be a decimal number.")
    if isinstance(valor, str) and len(valor) > 64:
        rechazar_datos(f"Field '{campo}' is too long.")
    try:
        numero = Decimal(valor)
    except (InvalidOperation, ValueError):
        rechazar_datos(f"Field '{campo}' must be a decimal number.")
    if not numero.is_finite() or numero < 0 or numero > maximo:
        rechazar_datos(f"Field '{campo}' is outside the supported range.")
    with localcontext() as contexto:
        contexto.prec = 50
        normalizado = numero.quantize(Decimal(1).scaleb(-decimales))
    if numero != normalizado:
        rechazar_datos(f"Field '{campo}' supports at most {decimales} decimal places.")
    return abs(normalizado) if normalizado == 0 else normalizado


def validar_simulacion(contenido) -> DatosSimulacion:
    if not isinstance(contenido, dict):
        rechazar_datos("Request body must be a JSON object.")
    if not CAMPOS_OBLIGATORIOS <= contenido.keys():
        rechazar_datos("Required simulation fields are missing.")
    if contenido.keys() - CAMPOS_OBLIGATORIOS - {"fecha_desembolso"}:
        rechazar_datos("Request contains unknown fields.")

    monto = validar_decimal(contenido["monto"], "monto", 2, MAXIMO_IMPORTE)
    tasa = validar_decimal(contenido["tasa"], "tasa", 12, MAXIMA_TASA)
    if monto == 0:
        rechazar_datos("Field 'monto' must be greater than zero.")
    if contenido["tipo_tasa"] not in ("NMV", "EA"):
        rechazar_datos("Field 'tipo_tasa' must be NMV or EA.")
    plazo = contenido["plazo_meses"]
    if type(plazo) is not int or not 1 <= plazo <= 600:
        rechazar_datos("Field 'plazo_meses' must be an integer between 1 and 600.")
    if contenido["modalidad_pago"] not in ("cuota_fija", "abono_constante_capital"):
        rechazar_datos("Field 'modalidad_pago' must be cuota_fija or abono_constante_capital.")

    fecha = datetime.now(ZoneInfo("America/Bogota")).date()
    if "fecha_desembolso" in contenido:
        valor = contenido["fecha_desembolso"]
        try:
            fecha = date.fromisoformat(valor)
        except (TypeError, ValueError):
            rechazar_datos("Field 'fecha_desembolso' must be a valid YYYY-MM-DD date.")
        if fecha.isoformat() != valor:
            rechazar_datos("Field 'fecha_desembolso' must use YYYY-MM-DD format.")
    if fecha.year + (fecha.month - 1 + plazo) // 12 > 9999:
        rechazar_datos("Payment dates exceed the supported calendar range.")
    return DatosSimulacion(
        monto=monto,
        tasa=tasa,
        tipo_tasa=contenido["tipo_tasa"],
        plazo_meses=plazo,
        modalidad_pago=contenido["modalidad_pago"],
        fecha_desembolso=fecha,
    )
