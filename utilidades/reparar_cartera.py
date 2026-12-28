"""Simula o aplica una reparación de un crédito con una huella previamente revisada."""

import argparse
import json
from datetime import date
from pathlib import Path
from uuid import UUID

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from aplicacion.fechas import fecha_negocio
from aplicacion.servicios.errores import ErrorOperacion
from aplicacion.servicios.reparacion import ErrorReparacion, reparar_credito
from utilidades.configuracion_bd import RAIZ, obtener_url


def reparar_cartera():
    argumentos = argparse.ArgumentParser(description="Reparación auditada; simula por defecto.")
    argumentos.add_argument("--credito", type=UUID)
    argumentos.add_argument("--fecha-corte", type=date.fromisoformat, default=fecha_negocio())
    argumentos.add_argument("--actor", required=True)
    argumentos.add_argument("--motivo", required=True)
    argumentos.add_argument("--confirmaciones", type=Path)
    argumentos.add_argument("--aplicar", action="store_true")
    argumentos.add_argument("--huella-esperada")
    opciones = argumentos.parse_args()
    if opciones.fecha_corte > fecha_negocio():
        argumentos.error("La fecha de corte no puede estar en el futuro.")
    if opciones.aplicar and not opciones.huella_esperada:
        argumentos.error("--aplicar requiere --huella-esperada de la simulación previa.")
    credito = opciones.credito
    if credito is None:
        datos = json.loads((RAIZ / "documentacion/evidencias/11-credito-creado.json").read_text())
        credito = UUID(datos["credito"]["id"])
    confirmaciones = []
    if opciones.confirmaciones:
        confirmaciones = json.loads(opciones.confirmaciones.read_text())
        if not isinstance(confirmaciones, list) or any(
            not isinstance(d, dict)
            or not {"medio_pago", "referencia_pago", "pago_conservar", "soporte"} <= d.keys()
            for d in confirmaciones
        ):
            argumentos.error(
                "Las confirmaciones deben ser una lista con canal, referencia, pago y soporte."
            )
    motor = create_engine(obtener_url(), hide_parameters=True, connect_args={"connect_timeout": 3})
    try:
        with Session(motor) as sesion:
            try:
                informe = reparar_credito(
                    sesion,
                    credito,
                    opciones.fecha_corte,
                    opciones.actor,
                    opciones.motivo,
                    aplicar=opciones.aplicar,
                    huella_esperada=opciones.huella_esperada,
                    confirmaciones=confirmaciones,
                )
            except (ErrorReparacion, ErrorOperacion, ValueError) as error:
                raise SystemExit(f"No se completó la reparación: {error}") from error
    finally:
        motor.dispose()
    carpeta = RAIZ / "documentacion/evidencias"
    carpeta.mkdir(exist_ok=True)
    sufijo = "aplicacion" if opciones.aplicar else "simulacion"
    (carpeta / f"24-reparacion-{sufijo}.json").write_text(
        json.dumps(informe, default=str, ensure_ascii=False, indent=2) + "\n"
    )
    lineas = [
        f"Reparación de cartera: {informe['modo']}",
        f"Crédito: {credito}; corte: {opciones.fecha_corte}",
        f"Actor: {opciones.actor}; motivo: {opciones.motivo}",
        f"Acciones propuestas o realizadas: {len(informe['acciones'])}",
        f"Verificación posterior: {informe['verificacion']}",
        f"Huella inicial: {informe['huella_inicial']}",
        "Se revirtió la transacción de simulación; no se guardaron cambios."
        if not opciones.aplicar
        else "Transacción confirmada con auditoría.",
    ]
    resumen = "\n".join(lineas) + "\n"
    (carpeta / f"24-reparacion-{sufijo}.txt").write_text(resumen)
    print(resumen, end="")


if __name__ == "__main__":
    reparar_cartera()
