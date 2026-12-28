from decimal import Decimal, InvalidOperation


def validar_limite_endeudamiento(valor) -> Decimal:
    if isinstance(valor, bool):
        raise ValueError("LIMITE_ENDEUDAMIENTO debe ser un decimal mayor que cero y hasta uno.")
    try:
        limite = Decimal(str(valor))
    except InvalidOperation as error:
        raise ValueError("LIMITE_ENDEUDAMIENTO debe ser un decimal válido.") from error
    if not limite.is_finite() or not 0 < limite <= 1:
        raise ValueError("LIMITE_ENDEUDAMIENTO debe ser mayor que cero y hasta uno.")
    if limite != limite.quantize(Decimal("0.000000000001")):
        raise ValueError("LIMITE_ENDEUDAMIENTO admite hasta doce decimales.")
    return limite
