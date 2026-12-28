"""Resuelve los casos del ejercicio 4 sin registrar operaciones en la base."""

import csv
import json
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

from aplicacion.servicios.contabilidad import (
    CUENTA_BANCOS,
    CUENTA_INGRESO_CORRIENTE,
    CUENTAS_CAPITAL,
    CUENTAS_INTERESES,
)
from aplicacion.servicios.finanzas import calcular_interes_simple, limitar_tasas
from aplicacion.servicios.simulacion import (
    DatosSimulacion,
    redondear_importe,
    simular_credito,
)

RAIZ = Path(__file__).resolve().parents[1]
LIMITE_EJERCICIO = Decimal("0.2762")


def construir_asientos(plan: dict) -> list[dict]:
    resumen = plan["resumen"]
    primera = plan["cuotas"][0]
    cero = Decimal("0.00")
    return [
        {
            "evento": "Desembolso",
            "fecha": resumen["fecha_desembolso"],
            "movimientos": [
                {"cuenta": CUENTAS_CAPITAL["A"], "debito": resumen["monto"], "credito": cero},
                {"cuenta": CUENTA_BANCOS, "debito": cero, "credito": resumen["monto"]},
            ],
        },
        {
            "evento": "Causación del primer mes",
            "fecha": primera["fecha_vencimiento"],
            "movimientos": [
                {
                    "cuenta": CUENTAS_INTERESES["A"],
                    "debito": primera["interes_corriente"],
                    "credito": cero,
                },
                {
                    "cuenta": CUENTA_INGRESO_CORRIENTE,
                    "debito": cero,
                    "credito": primera["interes_corriente"],
                },
            ],
        },
        {
            "evento": "Recaudo de la primera cuota",
            "fecha": primera["fecha_vencimiento"],
            "movimientos": [
                {"cuenta": CUENTA_BANCOS, "debito": primera["valor_total"], "credito": cero},
                {
                    "cuenta": CUENTAS_INTERESES["A"],
                    "debito": cero,
                    "credito": primera["interes_corriente"],
                },
                {
                    "cuenta": CUENTAS_CAPITAL["A"],
                    "debito": cero,
                    "credito": primera["abono_capital"],
                },
            ],
        },
    ]


def resolver_ejercicio() -> dict:
    entrada = json.loads((RAIZ / "ejemplos/simulacion_cuota_fija.json").read_text())
    casos = {}
    for nombre, monto in (
        ("teorico", Decimal("10000000.00")),
        ("practico", Decimal(entrada["monto"])),
    ):
        plan = simular_credito(
            DatosSimulacion(
                monto=monto,
                tasa=Decimal(entrada["tasa"]),
                tipo_tasa=entrada["tipo_tasa"],
                plazo_meses=entrada["plazo_meses"],
                modalidad_pago=entrada["modalidad_pago"],
                fecha_desembolso=date.fromisoformat(entrada["fecha_desembolso"]),
            )
        )
        casos[nombre] = {"plan": plan, "asientos": construir_asientos(plan)}
    plan = casos["practico"]["plan"]
    sexta = plan["cuotas"][5]
    _, tasa_mora = limitar_tasas(plan["resumen"]["tasa_mensual"], LIMITE_EJERCICIO)
    mora = redondear_importe(calcular_interes_simple(sexta["abono_capital"], tasa_mora, 15))
    return {
        "supuestos": {
            "caso_teorico": "10 millones; se asumen la tasa, plazo y fechas del caso práctico.",
            "categoria_contable": "Categoría contable A, sin seguros ni otros cargos.",
            "pagos": "Primera cuota oportuna; para mora, cuotas 1 a 5 pagadas oportunamente.",
            "limite": "27.62 % EA supuesto por el PDF, no certificación real de marzo de 2026.",
            "base_mora": "Capital de la cuota 6; interés simple con mes comercial de 30 días.",
        },
        "casos": casos,
        "mora_cuota_seis": {
            "vencimiento": sexta["fecha_vencimiento"],
            "fecha_pago": (
                date.fromisoformat(sexta["fecha_vencimiento"]) + timedelta(days=15)
            ).isoformat(),
            "dias_atraso": 15,
            "capital_vencido": sexta["abono_capital"],
            "limite_efectivo_anual": LIMITE_EJERCICIO,
            "tasa_mensual_aplicada": tasa_mora,
            "importe": mora,
        },
    }


def formatear_importe(importe: Decimal) -> str:
    return f"{importe:,.2f}".translate(str.maketrans({",": ".", ".": ","}))


def presentar_asientos(asientos: list[dict], nombres: dict[str, str]) -> list[str]:
    lineas = []
    for asiento in asientos:
        lineas.extend(
            [
                f"### {asiento['evento']} · {asiento['fecha']}",
                "",
                "| Código | Nombre de cuenta | Débito COP | Crédito COP |",
                "| --- | --- | ---: | ---: |",
            ]
        )
        for movimiento in asiento["movimientos"]:
            lineas.append(
                f"| {movimiento['cuenta']} | {nombres[movimiento['cuenta']]} | "
                f"{formatear_importe(movimiento['debito'])} | "
                f"{formatear_importe(movimiento['credito'])} |"
            )
        debitos = sum(movimiento["debito"] for movimiento in asiento["movimientos"])
        creditos = sum(movimiento["credito"] for movimiento in asiento["movimientos"])
        lineas.extend(
            [
                f"| | **Total** | **{formatear_importe(debitos)}** | "
                f"**{formatear_importe(creditos)}** |",
                "",
            ]
        )
    return lineas


def generar_informe():
    informe = resolver_ejercicio()
    destino = RAIZ / "ejercicio4"
    evidencias = RAIZ / "documentacion/evidencias"
    catalogo = json.loads((RAIZ / "datos_iniciales/cuentas_contables.json").read_text())
    nombres = {cuenta["codigo"]: cuenta["nombre"] for cuenta in catalogo["cuentas"]}
    plan = informe["casos"]["practico"]["plan"]
    mora = informe["mora_cuota_seis"]
    lineas = [
        "# Cálculos y asientos del ejercicio 4",
        "",
        "Generado con `uv run python -m utilidades.generar_informe_financiero`.",
        "No se crean créditos, pagos ni asientos en PostgreSQL.",
        "",
        "## Supuestos",
        "",
        *[f"- {texto}" for texto in informe["supuestos"].values()],
        "",
        "Importes en COP, coma decimal y punto de miles. Redondeo HALF_UP a centavos;",
        "la última cuota se ajusta para dejar capital en cero. Las tasas usan Decimal.",
        "Los asientos emplean el subconjunto financiero CUIF documentado en",
        "[fuentes contables](../documentacion/fuentes_contables.md).",
        "",
        "## 4.2. Tabla de amortización completa · 20 millones",
        "",
        "| Cuota | Vencimiento | Saldo inicial | Interés | Capital | Cuota total | Saldo final |",
        "| ---: | --- | ---: | ---: | ---: | ---: | ---: |",
    ]
    saldo = plan["resumen"]["monto"]
    filas_csv = []
    for fila in plan["cuotas"]:
        numeros = [
            saldo,
            fila["interes_corriente"],
            fila["abono_capital"],
            fila["valor_total"],
            fila["saldo_capital"],
        ]
        lineas.append(
            f"| {fila['numero_cuota']} | {fila['fecha_vencimiento']} | "
            + " | ".join(formatear_importe(numero) for numero in numeros)
            + " |"
        )
        filas_csv.append(
            [
                fila["numero_cuota"],
                fila["fecha_vencimiento"],
                *[f"{numero:.2f}" for numero in numeros],
            ]
        )
        saldo = fila["saldo_capital"]
    totales = plan["totales"]
    lineas.extend(
        [
            f"| **Total** | | | **{formatear_importe(totales['intereses'])}** | "
            f"**{formatear_importe(totales['capital'])}** | "
            f"**{formatear_importe(totales['total_pagar'])}** | **0,00** |",
            "",
            "El costo solicitado por el PDF es el total de intereses, sin cargos adicionales:",
            f"**{formatear_importe(totales['intereses'])} COP**.",
            "",
            "## Mora de la cuota 6",
            "",
            f"Vence el {mora['vencimiento']} y se paga el {mora['fecha_pago']}.",
            f"Capital vencido: **{formatear_importe(mora['capital_vencido'])} COP**.",
            "",
            "```text",
            "i_mora = min(0.02 × 1.5, (1 + 0.2762)^(1/12) - 1)",
            f"i_mora = {mora['tasa_mensual_aplicada']:.14f}",
            "I_mora = capital_vencido × (i_mora / 30) × 15",
            f"I_mora = {mora['importe']:.2f} COP",
            "```",
            "",
            "Se cobra sobre el capital vencido, no sobre la cuota completa ni todo el crédito.",
            "El atraso es un escenario adicional: no modifica el costo base del plan puntual.",
            "No se genera otra tabla de cuotas ni se simulan efectos posteriores del pago tardío.",
            "",
            "## 4.1. Asientos del caso teórico · 10 millones",
            "",
            *presentar_asientos(informe["casos"]["teorico"]["asientos"], nombres),
            "## 4.2. Asientos del caso práctico · 20 millones",
            "",
            *presentar_asientos(informe["casos"]["practico"]["asientos"], nombres),
            "La causación reconoce el ingreso una vez. El recaudo cancela intereses por cobrar",
            "y recupera capital; no vuelve a acreditar ingresos financieros.",
            "La presentación agrupa la causación del primer mes; el sistema operativo",
            "puede reconocerla por días y acumular el mismo total al cierre del período.",
            "",
        ]
    )
    (destino / "calculos.md").write_text("\n".join(lineas))
    with (destino / "tabla_amortizacion.csv").open("w", newline="") as archivo:
        escritor = csv.writer(archivo)
        escritor.writerow(
            [
                "cuota",
                "vencimiento",
                "saldo_inicial",
                "interes",
                "capital",
                "cuota_total",
                "saldo_final",
            ]
        )
        escritor.writerows(filas_csv)
    evidencias.mkdir(parents=True, exist_ok=True)
    (evidencias / "20-calculos-financieros.json").write_text(
        json.dumps(informe, default=str, ensure_ascii=False, indent=2) + "\n"
    )
    resumen = [
        "Ejercicio 4: cálculos financieros y asientos de ejemplo",
        "Capital: 20.000.000,00 COP; 24 % NMV; 12 meses; desembolso 2026-03-01.",
        f"Cuota regular: {formatear_importe(plan['resumen']['cuota_regular'])} COP.",
        f"Total intereses: {formatear_importe(totales['intereses'])} COP.",
        f"Total a pagar: {formatear_importe(totales['total_pagar'])} COP.",
        "24 % NMV equivale a 26,8241794563 % EA < 27,62 % EA supuesto por el PDF.",
        f"Mora cuota 6, 15 días: {formatear_importe(mora['importe'])} COP.",
        "Saldo final: 0,00 COP; seis asientos de ejemplo con partida doble.",
        "Tabla y asientos: ejercicio4/calculos.md; "
        "tabla exportable: ejercicio4/tabla_amortizacion.csv.",
        "No se modificó la base de datos ni se crearon operaciones financieras.",
    ]
    texto = "\n".join(resumen) + "\n"
    (evidencias / "20-calculos-financieros.txt").write_text(texto)
    print(texto, end="")


if __name__ == "__main__":
    generar_informe()
