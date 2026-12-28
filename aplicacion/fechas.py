from datetime import date, datetime
from zoneinfo import ZoneInfo


def fecha_negocio() -> date:
    return datetime.now(ZoneInfo("America/Bogota")).date()
