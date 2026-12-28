from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from aplicacion.servicios.simulacion import MAXIMO_IMPORTE
from aplicacion.validaciones.simulacion import rechazar_datos, validar_decimal

MEDIOS_PAGO = ("PSE", "CONSIGNACION", "DEBITO_AUTOMATICO", "CORRESPONSAL_BANCARIO")


@dataclass(frozen=True)
class SolicitudPago:
    monto: Decimal
    medio_pago: str
    referencia_pago: str
    fecha_pago: date | None


def validar_pago(contenido, fecha_operacion: date) -> SolicitudPago:
    obligatorios = {"monto", "medio_pago", "referencia_pago"}
    if not isinstance(contenido, dict) or not obligatorios <= contenido.keys():
        rechazar_datos("Required payment fields are missing.")
    if contenido.keys() - obligatorios - {"fecha_pago"}:
        rechazar_datos("Request contains unknown fields.")
    monto = validar_decimal(contenido["monto"], "monto", 2, MAXIMO_IMPORTE)
    if monto <= 0:
        rechazar_datos("Field 'monto' must be greater than zero.")
    medio = contenido["medio_pago"]
    if medio not in MEDIOS_PAGO:
        rechazar_datos("Field 'medio_pago' is not supported.")
    referencia = contenido["referencia_pago"]
    if not isinstance(referencia, str) or not 1 <= len(referencia.strip()) <= 150:
        rechazar_datos("Field 'referencia_pago' must contain between 1 and 150 characters.")
    if any(ord(caracter) < 32 or ord(caracter) == 127 for caracter in referencia):
        rechazar_datos("Field 'referencia_pago' cannot contain control characters.")
    fecha = None
    if "fecha_pago" in contenido:
        valor = contenido["fecha_pago"]
        try:
            fecha = date.fromisoformat(valor)
        except (TypeError, ValueError):
            rechazar_datos("Field 'fecha_pago' must be a valid YYYY-MM-DD date.")
        if fecha.isoformat() != valor or fecha > fecha_operacion:
            rechazar_datos("Field 'fecha_pago' must use YYYY-MM-DD and cannot be in the future.")
    return SolicitudPago(monto, medio, referencia.strip(), fecha)
