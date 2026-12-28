from datetime import date

from aplicacion.validaciones.simulacion import rechazar_datos


def validar_corte(parametros, fecha_actual: date) -> date:
    if set(parametros) - {"fecha_corte"}:
        rechazar_datos("Query contains unknown parameters.")
    if hasattr(parametros, "getlist") and len(parametros.getlist("fecha_corte")) > 1:
        rechazar_datos("Query parameter 'fecha_corte' cannot be repeated.")
    if "fecha_corte" not in parametros:
        return fecha_actual
    valor = parametros["fecha_corte"]
    try:
        fecha = date.fromisoformat(valor)
    except (TypeError, ValueError):
        rechazar_datos("Query parameter 'fecha_corte' must be a valid YYYY-MM-DD date.")
    if fecha.isoformat() != valor or fecha > fecha_actual:
        rechazar_datos(
            "Query parameter 'fecha_corte' must use YYYY-MM-DD and cannot be in the future."
        )
    return fecha
