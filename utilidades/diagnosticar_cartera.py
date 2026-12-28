"""Ejecuta el diagnóstico sin modificar la cartera ni el libro contable."""

import argparse
import json
from datetime import date

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from aplicacion.fechas import fecha_negocio
from aplicacion.servicios.diagnostico import diagnosticar
from utilidades.configuracion_bd import RAIZ, obtener_url


def resumir_diagnostico(informe: dict) -> str:
    intereses = informe["intereses"]
    lineas = [
        f"Diagnóstico de cartera al {informe['fecha_corte']}",
        f"Resultado: {informe['resumen']['estado']}",
        "Hallazgos SQL (filas o grupos, no clientes únicos):",
        *[f"  {nombre}: {len(filas)}" for nombre, filas in informe["consultas"].items()],
        "Asientos legados conservados con sustituto: "
        f"{len(informe['asientos_legados_sustituidos'])}",
        f"Créditos con intereses revisados: {intereses['creditos_revisados']}",
        f"Créditos pendientes de revisar: {intereses['creditos_pendientes']}",
        f"Causaciones diarias faltantes: {len(intereses['faltantes'])}",
        f"Causaciones con diferencias: {len(intereses['diferencias'])}",
        f"Errores que impiden completar la proyección: {len(intereses['errores_proyeccion'])}",
        "Transacción REPEATABLE READ, READ ONLY; no se modificó la base.",
    ]
    return "\n".join(lineas) + "\n"


def diagnosticar_cartera() -> int:
    argumentos = argparse.ArgumentParser(description="Diagnóstico de cartera de solo lectura.")
    argumentos.add_argument("--fecha-corte", type=date.fromisoformat, default=fecha_negocio())
    argumentos.add_argument("--maximo-creditos", type=int, default=100)
    opciones = argumentos.parse_args()
    if not 1 <= opciones.maximo_creditos <= 1000:
        argumentos.error("El máximo de créditos debe estar entre 1 y 1000.")
    if opciones.fecha_corte > fecha_negocio():
        argumentos.error("La fecha de corte no puede estar en el futuro.")
    motor = create_engine(obtener_url(), hide_parameters=True, connect_args={"connect_timeout": 3})
    try:
        with Session(motor) as sesion:
            informe = diagnosticar(sesion, opciones.fecha_corte, opciones.maximo_creditos)
    finally:
        motor.dispose()
    carpeta = RAIZ / "documentacion/evidencias"
    carpeta.mkdir(exist_ok=True)
    (carpeta / "22-diagnostico-cartera.json").write_text(
        json.dumps(informe, default=str, ensure_ascii=False, indent=2) + "\n"
    )
    resumen = resumir_diagnostico(informe)
    (carpeta / "22-diagnostico-cartera.txt").write_text(resumen)
    print(resumen, end="")
    return 0 if informe["resumen"]["estado"] == "sin_hallazgos" else 2


if __name__ == "__main__":
    raise SystemExit(diagnosticar_cartera())
