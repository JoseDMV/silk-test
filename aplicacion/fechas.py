import os
import re
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from dotenv import load_dotenv
from flask import current_app, has_app_context


def configurar_reloj(configuracion) -> None:
    load_dotenv(Path(__file__).resolve().parents[1] / ".env", override=False)
    modo = configuracion.get("MODO_DEMOSTRACION", os.getenv("MODO_DEMOSTRACION", "false"))
    if isinstance(modo, str) and modo.lower() in ("true", "false"):
        modo = modo.lower() == "true"
    if type(modo) is not bool:
        raise ValueError("MODO_DEMOSTRACION debe ser true o false.")
    fecha = configuracion.get("FECHA_DEMOSTRACION", os.getenv("FECHA_DEMOSTRACION", ""))
    if not modo and fecha:
        raise ValueError("FECHA_DEMOSTRACION requiere activar MODO_DEMOSTRACION explícitamente.")
    if modo:
        if type(fecha) is date:
            fecha_fija = fecha
        elif isinstance(fecha, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", fecha):
            fecha_fija = date.fromisoformat(fecha)
        else:
            raise ValueError("El modo de demostración requiere una fecha válida YYYY-MM-DD.")
    else:
        fecha_fija = None
    configuracion["MODO_DEMOSTRACION"] = modo
    configuracion["FECHA_DEMOSTRACION"] = fecha_fija


def fecha_actual_colombia() -> date:
    return datetime.now(ZoneInfo("America/Bogota")).date()


def fecha_negocio() -> date:
    if has_app_context():
        configuracion = current_app.config
    else:
        configuracion = {}
        configurar_reloj(configuracion)
    if configuracion["MODO_DEMOSTRACION"]:
        return configuracion["FECHA_DEMOSTRACION"]
    return fecha_actual_colombia()
