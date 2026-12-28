from calendar import monthrange
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_DOWN, ROUND_HALF_UP, Decimal, localcontext

CENTAVO = Decimal("0.01")
PRECISION_TASA = Decimal("0.000000000001")
MAXIMO_IMPORTE = Decimal("9999999999999999.99")
MAXIMA_TASA = Decimal("999999.999999999999")


class ErrorSimulacion(ValueError):
    pass


@dataclass(frozen=True)
class DatosSimulacion:
    monto: Decimal
    tasa: Decimal
    tipo_tasa: str
    plazo_meses: int
    modalidad_pago: str
    fecha_desembolso: date


def convertir_tasas(tasa: Decimal, tipo_tasa: str) -> tuple[Decimal, Decimal]:
    with localcontext() as contexto:
        contexto.prec = 50
        if tipo_tasa == "NMV":
            mensual = tasa / 12
            efectiva_anual = (1 + mensual) ** 12 - 1
        elif tipo_tasa == "EA":
            mensual = (1 + tasa) ** (Decimal(1) / 12) - 1
            efectiva_anual = tasa
        else:
            raise ErrorSimulacion("Interest rate type must be NMV or EA.")
        if efectiva_anual > MAXIMA_TASA:
            raise ErrorSimulacion("Effective annual rate exceeds supported precision.")
        return mensual, efectiva_anual


def calcular_vencimiento(fecha: date, meses: int) -> date:
    desplazamiento = fecha.month - 1 + meses
    anio = fecha.year + desplazamiento // 12
    mes = desplazamiento % 12 + 1
    dia = min(fecha.day, monthrange(anio, mes)[1])
    return date(anio, mes, dia)


def redondear_importe(valor: Decimal) -> Decimal:
    return valor.quantize(CENTAVO, rounding=ROUND_HALF_UP)


def simular_credito(datos: DatosSimulacion) -> dict:
    with localcontext() as contexto:
        contexto.prec = 50
        mensual, efectiva_anual = convertir_tasas(datos.tasa, datos.tipo_tasa)
        capital_constante = (datos.monto / datos.plazo_meses).quantize(CENTAVO, rounding=ROUND_DOWN)
        if capital_constante < CENTAVO:
            raise ErrorSimulacion("Amount is too small for the requested term.")
        if mensual == 0:
            cuota_regular = redondear_importe(datos.monto / datos.plazo_meses)
        else:
            factor = (1 + mensual) ** datos.plazo_meses
            cuota_regular = redondear_importe(datos.monto * mensual * factor / (factor - 1))

        cuotas = []
        saldo = datos.monto
        for numero in range(1, datos.plazo_meses + 1):
            interes = redondear_importe(saldo * mensual)
            if numero == datos.plazo_meses:
                capital = saldo
            elif datos.modalidad_pago == "cuota_fija":
                capital = cuota_regular - interes
            else:
                capital = capital_constante
            if capital <= 0 or (numero < datos.plazo_meses and capital >= saldo):
                raise ErrorSimulacion(
                    "Amount and term cannot produce positive installments with cent precision."
                )
            total = capital + interes
            if total > MAXIMO_IMPORTE:
                raise ErrorSimulacion("Installment amount exceeds supported precision.")
            saldo -= capital
            cuotas.append(
                {
                    "numero_cuota": numero,
                    "fecha_vencimiento": calcular_vencimiento(
                        datos.fecha_desembolso, numero
                    ).isoformat(),
                    "abono_capital": capital,
                    "interes_corriente": interes,
                    "seguro_vida": Decimal("0.00"),
                    "otros_conceptos": Decimal("0.00"),
                    "valor_total": total,
                    "saldo_capital": saldo,
                }
            )

        totales = {
            "capital": sum((cuota["abono_capital"] for cuota in cuotas), Decimal("0.00")),
            "intereses": sum((cuota["interes_corriente"] for cuota in cuotas), Decimal("0.00")),
            "seguros": Decimal("0.00"),
            "otros_conceptos": Decimal("0.00"),
            "total_pagar": sum((cuota["valor_total"] for cuota in cuotas), Decimal("0.00")),
        }
        return {
            "resumen": {
                "monto": datos.monto,
                "tasa_original": datos.tasa.quantize(PRECISION_TASA),
                "tipo_tasa": datos.tipo_tasa,
                "tasa_mensual": mensual.quantize(PRECISION_TASA),
                "tasa_efectiva_anual": efectiva_anual.quantize(PRECISION_TASA),
                "plazo_meses": datos.plazo_meses,
                "modalidad_pago": datos.modalidad_pago,
                "fecha_desembolso": datos.fecha_desembolso.isoformat(),
                "cuota_regular": cuota_regular if datos.modalidad_pago == "cuota_fija" else None,
            },
            "cuotas": cuotas,
            "totales": totales,
        }
