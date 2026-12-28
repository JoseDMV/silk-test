from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from uuid import UUID

from aplicacion.servicios.simulacion import MAXIMO_IMPORTE, DatosSimulacion
from aplicacion.validaciones.simulacion import rechazar_datos, validar_decimal, validar_simulacion


@dataclass(frozen=True)
class SolicitudCredito:
    cliente_id: UUID
    monto_solicitado: Decimal
    condiciones: DatosSimulacion


def validar_creacion(contenido, fecha_operacion: date) -> SolicitudCredito:
    obligatorios = {"cliente_id", "monto", "tasa", "tipo_tasa", "plazo_meses", "modalidad_pago"}
    opcionales = {"monto_aprobado", "fecha_desembolso"}
    if not isinstance(contenido, dict) or not obligatorios <= contenido.keys():
        rechazar_datos("Required loan fields are missing.")
    if contenido.keys() - obligatorios - opcionales:
        rechazar_datos("Request contains unknown fields.")
    try:
        if not isinstance(contenido["cliente_id"], str):
            raise ValueError
        cliente = UUID(contenido["cliente_id"])
    except ValueError:
        rechazar_datos("Field 'cliente_id' must be a valid UUID.")
    solicitado = validar_decimal(contenido["monto"], "monto", 2, MAXIMO_IMPORTE)
    aprobado = validar_decimal(
        contenido.get("monto_aprobado", contenido["monto"]), "monto_aprobado", 2, MAXIMO_IMPORTE
    )
    if solicitado <= 0 or aprobado <= 0 or aprobado > solicitado:
        rechazar_datos("Approved amount must be positive and cannot exceed requested amount.")
    parametros = {campo: contenido[campo] for campo in obligatorios - {"cliente_id"}}
    parametros["monto"] = aprobado
    parametros["fecha_desembolso"] = contenido.get("fecha_desembolso", fecha_operacion.isoformat())
    condiciones = validar_simulacion(parametros)
    if condiciones.fecha_desembolso != fecha_operacion:
        rechazar_datos("Disbursement date must be today's business date.")
    return SolicitudCredito(cliente, solicitado, condiciones)
