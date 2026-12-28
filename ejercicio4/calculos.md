# Cálculos y asientos del ejercicio 4

Generado con `uv run python -m utilidades.generar_informe_financiero`.
No se crean créditos, pagos ni asientos en PostgreSQL.

## Supuestos

- 10 millones; se asumen la tasa, plazo y fechas del caso práctico.
- Categoría contable A, sin seguros ni otros cargos.
- Primera cuota oportuna; para mora, cuotas 1 a 5 pagadas oportunamente.
- 27.62 % EA supuesto por el PDF, no certificación real de marzo de 2026.
- Capital de la cuota 6; interés simple con mes comercial de 30 días.

Importes en COP, coma decimal y punto de miles. Redondeo HALF_UP a centavos;
la última cuota se ajusta para dejar capital en cero. Las tasas usan Decimal.
Los asientos emplean el subconjunto financiero CUIF documentado en
[fuentes contables](../documentacion/fuentes_contables.md).

## 4.2. Tabla de amortización completa · 20 millones

| Cuota | Vencimiento | Saldo inicial | Interés | Capital | Cuota total | Saldo final |
| ---: | --- | ---: | ---: | ---: | ---: | ---: |
| 1 | 2026-04-01 | 20.000.000,00 | 400.000,00 | 1.491.191,93 | 1.891.191,93 | 18.508.808,07 |
| 2 | 2026-05-01 | 18.508.808,07 | 370.176,16 | 1.521.015,77 | 1.891.191,93 | 16.987.792,30 |
| 3 | 2026-06-01 | 16.987.792,30 | 339.755,85 | 1.551.436,08 | 1.891.191,93 | 15.436.356,22 |
| 4 | 2026-07-01 | 15.436.356,22 | 308.727,12 | 1.582.464,81 | 1.891.191,93 | 13.853.891,41 |
| 5 | 2026-08-01 | 13.853.891,41 | 277.077,83 | 1.614.114,10 | 1.891.191,93 | 12.239.777,31 |
| 6 | 2026-09-01 | 12.239.777,31 | 244.795,55 | 1.646.396,38 | 1.891.191,93 | 10.593.380,93 |
| 7 | 2026-10-01 | 10.593.380,93 | 211.867,62 | 1.679.324,31 | 1.891.191,93 | 8.914.056,62 |
| 8 | 2026-11-01 | 8.914.056,62 | 178.281,13 | 1.712.910,80 | 1.891.191,93 | 7.201.145,82 |
| 9 | 2026-12-01 | 7.201.145,82 | 144.022,92 | 1.747.169,01 | 1.891.191,93 | 5.453.976,81 |
| 10 | 2027-01-01 | 5.453.976,81 | 109.079,54 | 1.782.112,39 | 1.891.191,93 | 3.671.864,42 |
| 11 | 2027-02-01 | 3.671.864,42 | 73.437,29 | 1.817.754,64 | 1.891.191,93 | 1.854.109,78 |
| 12 | 2027-03-01 | 1.854.109,78 | 37.082,20 | 1.854.109,78 | 1.891.191,98 | 0,00 |
| **Total** | | | **2.694.303,21** | **20.000.000,00** | **22.694.303,21** | **0,00** |

El costo solicitado por el PDF es el total de intereses, sin cargos adicionales:
**2.694.303,21 COP**.

## Mora de la cuota 6

Vence el 2026-09-01 y se paga el 2026-09-16.
Capital vencido: **1.646.396,38 COP**.

```text
i_mora = min(0.02 × 1.5, (1 + 0.2762)^(1/12) - 1)
i_mora = 0.02053184632526
I_mora = capital_vencido × (i_mora / 30) × 15
I_mora = 16901.78 COP
```

Se cobra sobre el capital vencido, no sobre la cuota completa ni todo el crédito.
El atraso es un escenario adicional: no modifica el costo base del plan puntual.
No se genera otra tabla de cuotas ni se simulan efectos posteriores del pago tardío.

## 4.1. Asientos del caso teórico · 10 millones

### Desembolso · 2026-03-01

| Código | Nombre de cuenta | Débito COP | Crédito COP |
| --- | --- | ---: | ---: |
| 140805 | CATEGORÍA A RIESGO NORMAL CARTERA Y OPERACIONES DE LEASING DE CONSUMO | 10.000.000,00 | 0,00 |
| 111505 | BANCOS NACIONALES | 0,00 | 10.000.000,00 |
| | **Total** | **10.000.000,00** | **10.000.000,00** |

### Causación del primer mes · 2026-04-01

| Código | Nombre de cuenta | Débito COP | Crédito COP |
| --- | --- | ---: | ---: |
| 160520 | CATEGORÍA A RIESGO NORMAL, CONSUMO | 200.000,00 | 0,00 |
| 410204 | CRÉDITOS DE CONSUMO | 0,00 | 200.000,00 |
| | **Total** | **200.000,00** | **200.000,00** |

### Recaudo de la primera cuota · 2026-04-01

| Código | Nombre de cuenta | Débito COP | Crédito COP |
| --- | --- | ---: | ---: |
| 111505 | BANCOS NACIONALES | 945.595,97 | 0,00 |
| 160520 | CATEGORÍA A RIESGO NORMAL, CONSUMO | 0,00 | 200.000,00 |
| 140805 | CATEGORÍA A RIESGO NORMAL CARTERA Y OPERACIONES DE LEASING DE CONSUMO | 0,00 | 745.595,97 |
| | **Total** | **945.595,97** | **945.595,97** |

## 4.2. Asientos del caso práctico · 20 millones

### Desembolso · 2026-03-01

| Código | Nombre de cuenta | Débito COP | Crédito COP |
| --- | --- | ---: | ---: |
| 140805 | CATEGORÍA A RIESGO NORMAL CARTERA Y OPERACIONES DE LEASING DE CONSUMO | 20.000.000,00 | 0,00 |
| 111505 | BANCOS NACIONALES | 0,00 | 20.000.000,00 |
| | **Total** | **20.000.000,00** | **20.000.000,00** |

### Causación del primer mes · 2026-04-01

| Código | Nombre de cuenta | Débito COP | Crédito COP |
| --- | --- | ---: | ---: |
| 160520 | CATEGORÍA A RIESGO NORMAL, CONSUMO | 400.000,00 | 0,00 |
| 410204 | CRÉDITOS DE CONSUMO | 0,00 | 400.000,00 |
| | **Total** | **400.000,00** | **400.000,00** |

### Recaudo de la primera cuota · 2026-04-01

| Código | Nombre de cuenta | Débito COP | Crédito COP |
| --- | --- | ---: | ---: |
| 111505 | BANCOS NACIONALES | 1.891.191,93 | 0,00 |
| 160520 | CATEGORÍA A RIESGO NORMAL, CONSUMO | 0,00 | 400.000,00 |
| 140805 | CATEGORÍA A RIESGO NORMAL CARTERA Y OPERACIONES DE LEASING DE CONSUMO | 0,00 | 1.491.191,93 |
| | **Total** | **1.891.191,93** | **1.891.191,93** |

La causación reconoce el ingreso una vez. El recaudo cancela intereses por cobrar
y recupera capital; no vuelve a acreditar ingresos financieros.
La presentación agrupa la causación del primer mes; el sistema operativo
puede reconocerla por días y acumular el mismo total al cierre del período.
