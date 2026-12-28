from decimal import Decimal, localcontext

from aplicacion.servicios.simulacion import convertir_tasas


def limitar_tasas(mensual: Decimal, usura_efectiva: Decimal) -> tuple[Decimal, Decimal]:
    with localcontext() as contexto:
        contexto.prec = 50
        limite_mensual, _ = convertir_tasas(usura_efectiva, "EA")
        return min(mensual, limite_mensual), min(mensual * Decimal("1.5"), limite_mensual)


def calcular_interes_simple(saldo: Decimal, mensual: Decimal, dias: int, base: int = 30) -> Decimal:
    with localcontext() as contexto:
        contexto.prec = 50
        return saldo * mensual * dias / base
