from decimal import Decimal, DecimalException

from flask.json.provider import DefaultJSONProvider


def leer_decimal(valor: str) -> Decimal:
    if len(valor) > 64:
        raise ValueError("JSON number is too long.")
    try:
        return Decimal(valor)
    except DecimalException as error:
        raise ValueError("Invalid JSON number.") from error


def rechazar_constante(valor: str):
    raise ValueError("Non-finite JSON numbers are not allowed.")


class ProveedorJSONDecimal(DefaultJSONProvider):
    def loads(self, valor, **opciones):
        opciones.setdefault("parse_float", leer_decimal)
        opciones.setdefault("parse_constant", rechazar_constante)
        return super().loads(valor, **opciones)
