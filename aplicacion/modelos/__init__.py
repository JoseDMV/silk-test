from aplicacion.extensiones import base_datos
from aplicacion.modelos.auditoria import EventoAuditoria, ProvisionCartera
from aplicacion.modelos.cartera import (
    AplicacionPago,
    Cargo,
    Cliente,
    Credito,
    Cuota,
    Pago,
    TasaUsura,
)
from aplicacion.modelos.contabilidad import AsientoContable, CuentaContable, MovimientoContable

__all__ = [
    "Cliente",
    "TasaUsura",
    "Credito",
    "Cuota",
    "Cargo",
    "Pago",
    "AplicacionPago",
    "CuentaContable",
    "AsientoContable",
    "MovimientoContable",
    "ProvisionCartera",
    "EventoAuditoria",
    "configurar_modelos",
]


def configurar_modelos() -> None:
    base_datos.Model.registry.configure()
