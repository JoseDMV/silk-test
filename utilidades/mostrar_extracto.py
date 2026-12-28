import argparse
import json
from datetime import date
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import urlopen
from uuid import UUID

from utilidades.configuracion_bd import RAIZ


def consultar_extracto(credito: UUID, puerto: int, fecha_corte: date | None = None) -> dict:
    url = f"http://127.0.0.1:{puerto}/api/v1/loans/{credito}/statement"
    if fecha_corte is not None:
        url += "?" + urlencode({"fecha_corte": fecha_corte.isoformat()})
    try:
        with urlopen(url, timeout=15) as respuesta:
            return json.load(respuesta)
    except HTTPError as error:
        raise SystemExit(f"La API devolvió HTTP {error.code}: {error.read().decode()}") from error


def resumir_extracto(datos: dict) -> str:
    resumen = datos["resumen"]
    lineas = [
        f"Extracto al {datos['fecha_corte']}",
        f"Crédito: {datos['credito']['id']}",
        f"Estado registrado: {datos['credito']['estado_registrado']}",
        f"Estado por saldos al corte: {datos['credito']['estado_al_corte']}",
        f"Capital pendiente: {resumen['capital_pendiente']} COP",
        f"Interés corriente pendiente: {resumen['intereses_corrientes_causados_no_cobrados']} COP",
        f"Interés de mora pendiente: {resumen['intereses_mora_pendientes']} COP",
        f"Total pendiente al corte: {resumen['total_pendiente']} COP",
        f"Días de mora: {resumen['dias_mora']}",
        f"Pagos registrados al corte: {len(datos['pagos'])}",
        f"Cuotas pagadas: {len(datos['cuotas_pagadas'])}; "
        f"pendientes: {len(datos['cuotas_pendientes'])}",
        f"Requiere contabilizar intereses: {datos['causacion']['requiere_contabilizacion']}",
        f"Historial requiere reparación: {datos['causacion']['historial_requiere_reparacion']}",
        "Cuota | Vencimiento | Estado | Pendiente reconocido/proyectado COP",
    ]
    cuotas = sorted(
        datos["cuotas_pagadas"] + datos["cuotas_pendientes"], key=lambda cuota: cuota["numero"]
    )
    lineas.extend(
        f"{cuota['numero']:>5} | {cuota['fecha_vencimiento']} | {cuota['estado']} | "
        f"{cuota['pendiente_al_corte']['total']}"
        for cuota in cuotas
    )
    lineas.append("Consulta GET de lectura; no registra cargos, pagos ni asientos.")
    return "\n".join(lineas) + "\n"


def mostrar_extracto() -> None:
    argumentos = argparse.ArgumentParser(
        description="Consultar y guardar un extracto de demostración."
    )
    argumentos.add_argument("--credito", type=UUID)
    argumentos.add_argument("--fecha-corte", type=date.fromisoformat)
    argumentos.add_argument("--puerto", type=int, default=8000)
    opciones = argumentos.parse_args()
    if not 1 <= opciones.puerto <= 65535:
        argumentos.error("El puerto debe estar entre 1 y 65535.")
    credito = opciones.credito
    if credito is None:
        creado = json.loads((RAIZ / "documentacion/evidencias/11-credito-creado.json").read_text())
        credito = UUID(creado["credito"]["id"])
    datos = consultar_extracto(credito, opciones.puerto, opciones.fecha_corte)
    carpeta = RAIZ / "documentacion/evidencias"
    carpeta.mkdir(exist_ok=True)
    (carpeta / "15-extracto.json").write_text(
        json.dumps(datos, indent=2, ensure_ascii=False) + "\n"
    )
    resumen = resumir_extracto(datos)
    (carpeta / "15-extracto.txt").write_text(resumen)
    print(resumen, end="")


if __name__ == "__main__":
    mostrar_extracto()
