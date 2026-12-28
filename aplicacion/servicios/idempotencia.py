import json
from datetime import date
from hashlib import sha256
from uuid import UUID

from sqlalchemy import text

from aplicacion.validaciones.pagos import SolicitudPago


def datos_canonicos(credito_id: UUID, solicitud: SolicitudPago, fecha_pago: date) -> str:
    return json.dumps(
        {
            "credito_id": str(credito_id),
            "monto": format(solicitud.monto, ".2f"),
            "medio_pago": solicitud.medio_pago,
            "referencia_pago": solicitud.referencia_pago,
            "fecha_pago": fecha_pago.isoformat(),
        },
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )


def obtener_huella(credito_id: UUID, solicitud: SolicitudPago, fecha_pago: date) -> str:
    return sha256(datos_canonicos(credito_id, solicitud, fecha_pago).encode()).hexdigest()


def bloquear_referencia(sesion, solicitud: SolicitudPago) -> None:
    clave = json.dumps(
        ["pago", solicitud.medio_pago, solicitud.referencia_pago], ensure_ascii=False
    )
    identificador = int.from_bytes(sha256(clave.encode()).digest()[:8], signed=True)
    sesion.execute(text("SELECT pg_advisory_xact_lock(:clave)"), {"clave": identificador})
