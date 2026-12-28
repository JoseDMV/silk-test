import argparse
import json
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from uuid import UUID

from utilidades.configuracion_bd import RAIZ


def enviar_pago(credito: UUID, cuerpo: bytes, puerto: int) -> tuple[int, dict]:
    solicitud = Request(
        f"http://127.0.0.1:{puerto}/api/v1/loans/{credito}/payments",
        data=cuerpo,
        headers={"Content-Type": "application/json"},
    )
    try:
        with urlopen(solicitud, timeout=15) as respuesta:
            return respuesta.status, json.load(respuesta)
    except HTTPError as error:
        contenido = error.read().decode()
        raise SystemExit(f"La API devolvió HTTP {error.code}: {contenido}") from error


def demostrar_pago() -> None:
    argumentos = argparse.ArgumentParser(
        description="Enviar dos veces el mismo pago de demostración."
    )
    argumentos.add_argument("--credito", type=UUID)
    argumentos.add_argument("--archivo", type=Path, default=RAIZ / "ejemplos/pago_parcial.json")
    argumentos.add_argument("--puerto", type=int, default=8000)
    opciones = argumentos.parse_args()
    if not 1 <= opciones.puerto <= 65535:
        argumentos.error("El puerto debe estar entre 1 y 65535.")
    credito = opciones.credito
    if credito is None:
        creado = json.loads((RAIZ / "documentacion/evidencias/11-credito-creado.json").read_text())
        credito = UUID(creado["credito"]["id"])
    cuerpo = opciones.archivo.read_bytes()
    primero, respuesta = enviar_pago(credito, cuerpo, opciones.puerto)
    segundo, repetida = enviar_pago(credito, cuerpo, opciones.puerto)
    if primero not in (200, 201) or segundo != 200 or respuesta != repetida:
        raise SystemExit("La demostración no obtuvo una respuesta idempotente.")
    carpeta = RAIZ / "documentacion/evidencias"
    carpeta.mkdir(exist_ok=True)
    for nombre, datos in (
        ("13-pago-primera-respuesta.json", respuesta),
        ("13-pago-repetido.json", repetida),
    ):
        (carpeta / nombre).write_text(json.dumps(datos, indent=2, ensure_ascii=False) + "\n")
    lineas = [
        f"Primera solicitud: HTTP {primero}",
        f"Segunda solicitud: HTTP {segundo}",
        f"Mismo identificador de pago: {respuesta['pago']['id'] == repetida['pago']['id']}",
        f"Importe del pago: {respuesta['pago']['monto']} COP",
        f"Saldo de capital tras ese pago: {respuesta['credito']['saldo_capital']} COP",
        f"Estado tras ese pago: {respuesta['credito']['estado']}",
        "Aplicaciones:",
    ]
    lineas.extend(
        f"  {fila['concepto']}: {fila['importe_aplicado']} COP"
        for fila in respuesta["aplicaciones"]
    )
    lineas.append("El reintento devolvió el resultado original y no registró otro pago.")
    resumen = "\n".join(lineas) + "\n"
    (carpeta / "13-idempotencia.txt").write_text(resumen)
    print(resumen, end="")


if __name__ == "__main__":
    demostrar_pago()
