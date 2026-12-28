# Ejercicio 4. Contabilidad y matemáticas financieras

El orden de las respuestas corresponde a la parte 4 del PDF. Las cifras se pueden
regenerar sin registrar operaciones en la base:

```bash
uv run python -m utilidades.generar_informe_financiero
```

- [Tabla completa, mora y asientos con códigos y nombres de cuentas](calculos.md).
- [Tabla de amortización exportable](tabla_amortizacion.csv).
- [Resultados completos en JSON](../documentacion/evidencias/20-calculos-financieros.json).

## 4.1. Preguntas teóricas

### 1. Tasa nominal, efectiva y conversión de 24 % NMV a EA

La nominal anual expresa la tasa con una frecuencia de capitalización; no mide por
sí sola el rendimiento efectivo anual. La efectiva anual incorpora el efecto de esa
frecuencia y permite comparar tasas sobre el mismo período.

Procedimiento:

```text
1. Convertir el porcentaje: j = 24 / 100 = 0.24
2. Obtener la tasa mensual vencida: i = j / 12 = 0.02 = 2 %
3. Obtener el factor de doce meses: (1 + i)^12 = 1.268241794562545318301696
4. Restar el capital inicial: EA = 1.268241794562545318301696 - 1
5. Expresar como porcentaje: EA ≈ 26.8241794563 %
```

24 % NMV y 24 % EA no representan el mismo costo. La conversión inversa es
`i_mensual = (1 + EA)^(1/12) - 1`; no se obtiene dividiendo una EA entre doce.

Código: [convertir_tasas](../aplicacion/servicios/simulacion.py).

### 2. Interés simple frente a compuesto

En el interés simple, los intereses no se agregan a la base que genera otros intereses:
`I = P × i × n`. Si el capital permanece en un millón, a 2 % mensual durante dos
meses produce 40.000 COP.

En el compuesto se acumulan los rendimientos de cada período:
`M = P × (1 + i)^n`; el mismo ejemplo produce 40.400 COP de interés.

En un crédito de consumo amortizable como el del examen se emplea la equivalencia
compuesta de tasas y la fórmula de anualidad para obtener una cuota constante.
Después, cada mes se cobra interés sobre el saldo de capital y la cuota cubre ese
interés más una amortización. No se debe multiplicar el capital original por la tasa
y el plazo sin considerar los abonos.

**Una fórmula con potencias no implica sumar intereses vencidos al capital.** En el
plan puntual, los intereses del mes se pagan con cada cuota; en esta implementación
la mora se calcula con interés simple y sin capitalizar intereses impagados.
El régimen contractual y legal de capitalización debe revisarse según producto y entidad;
no se presume una autorización general. La distinción entre fórmula de cuota y
capitalización también se explica en la
[sentencia del Consejo de Estado, expediente 21017 de 2024](https://www.consejodeestado.gov.co/documentos/boletines/278/202_SENTENCIA_21017HUMBERTORODRIGU_20240401112352.pdf).

### 3. Partida doble y asientos del crédito de 10 millones

Cada hecho tiene débitos y créditos por el mismo importe. Un desembolso cambia bancos
por una cuenta por cobrar: disminuye un activo y aumenta otro. La causación reconoce
un ingreso y su derecho de cobro. El recaudo recibe dinero y cancela ese derecho, sin
reconocer el ingreso una segunda vez.

El enunciado pide PUC. Para mantener coherencia con el contexto de una entidad financiera,
se utiliza el subconjunto CUIF ya documentado, sin mezclarlo con el PUC comercial.
La CBF incluye el CUIF en su parte 3, capítulo 2; ver
[índice oficial de la SFC](https://www.superfinanciera.gov.co/publicaciones/10116238/indice-circular-basica-financiera-circular-externa-004-de-2026/)
y [fuentes del catálogo de la demo](../documentacion/fuentes_contables.md).

Para el ejemplo de 10 millones, el PDF no define tasa ni plazo. Se asumen **24 % NMV,
12 meses, desembolso el 01/03/2026, categoría A y ausencia de otros cargos**.

| Evento | Débito | Crédito |
| --- | --- | --- |
| Desembolso | 140805, capital de consumo A: 10.000.000,00 | 111505, bancos: 10.000.000,00 |
| Causación primer mes | 160520, intereses por cobrar consumo A: 200.000,00 | 410204, ingreso de consumo: 200.000,00 |
| Primera cuota | 111505, bancos: 945.595,97 | 160520: 200.000,00; 140805: 745.595,97 |

Los [asientos desarrollados](calculos.md) incluyen fecha, denominación completa,
débitos, créditos y totales de cada asiento. La cuota del ejemplo de 10 millones se
calcula por separado; no se divide una cuota ya redondeada del crédito de 20 millones.

### 4. Provisión de cartera y modelo de datos

La provisión reconoce una pérdida estimada por riesgo de incumplimiento; reduce el
valor neto recuperable de la cartera. No es un pago, un castigo ni una condonación.

Para cartera sujeta al modelo de pérdida esperada de la SFC, el esquema conceptual es:

```text
Pérdida esperada = PI × PDI × Exposición
PI: probabilidad de incumplimiento.
PDI: proporción de pérdida si ocurre incumplimiento.
Exposición: saldo considerado por el modelo, no solo capital original.
```

Se deben aplicar el modelo de referencia correspondiente —MRCO para consumo— o un
modelo interno con no objeción de la SFC, sus segmentaciones, garantías y parámetros.
También se consideran los componentes contracíclicos y la provisión individual adicional
de consumo aplicables. Un porcentaje fijo por categoría A–E no reemplaza esas reglas.
Marco consultado al 28/12/2026: CBF, parte 1, capítulo 1, sección 3, párrafos
1.1.3.27–1.1.3.35 y anexo 1; ver
[texto de la Circular Externa 004 de 2026, compilación oficial](https://normativa.colpensiones.gov.co/colpensiones/compilacion/docs/circular_superfinanciera_0004_2026.htm).
Para evaluaciones históricas se conserva la norma y versión aplicables a su fecha.

Ejemplo aritmético **didáctico, no parámetros oficiales ni provisión regulatoria completa**:
una exposición de 10 millones, PI de 4 % y PDI de 60 % dan una pérdida esperada base
de `10.000.000 × 0.04 × 0.60 = 240.000 COP`.

La tabla `provisiones_cartera` ya conserva:

| Dato | Propósito |
| --- | --- |
| `credito_id`, `fecha_evaluacion` | Identificar obligación y corte del cálculo. |
| `categoria_riesgo`, `base_expuesta` | Congelar la evaluación y la exposición utilizadas. |
| `metodo`, `version_metodo`, `fuente` | Poder reproducir el cálculo y verificar su respaldo. |
| `parametros_calculo` JSONB | Guardar PI, PDI, segmento, garantías y componentes utilizados. |
| `monto_provision`, `asiento_id` | Conectar la estimación con su reconocimiento contable. |

La categoría al otorgamiento no reemplaza una evaluación posterior del crédito.
Cada corte debe guardar su propia clasificación y parámetros; no se sobrescriben las
bases de cálculo previas. El reconocimiento contable debita gasto de deterioro y acredita
la corrección de valor de cartera; las variaciones posteriores se registran por su diferencia,
sin constituir de nuevo toda la provisión cada mes.

El esquema y el ORM están implementados; **no hay un motor regulatorio MRCO implementado**.
El ejemplo de 240.000 no se inserta ni se presenta como resultado de ese modelo.
Ver [diccionario](../documentacion/diccionario_base_datos.md) y
[modelo ProvisionCartera](../aplicacion/modelos/auditoria.py).

### 5. Causación frente a caja

Por causación se reconoce el ingreso cuando se genera, aunque todavía no se cobre.
Por caja se reconoce al recibir dinero. Si no se causaran los intereses, se ocultarían
los derechos de cobro y el resultado del período dependería del momento del pago.

Ejemplo práctico: al terminar el primer mes se debitan 400.000 COP de intereses por
cobrar y se acredita ingreso por igual valor. Cuando llega la cuota, se acredita esa
cuenta por cobrar, no nuevamente el ingreso. Las cuentas y los asientos separan ambos
momentos. La causación diaria del sistema se acumula al cierre mensual; el tratamiento
regulatorio de suspensión de causación o deterioro para cartera problemática requiere
las reglas correspondientes y no debe confundirse con recaudo.

### 6. Usura, certificación, periodicidad y consecuencias

El límite de usura se determina a partir de 1,5 veces el interés bancario corriente
certificado por la SFC para la modalidad y vigencia correspondientes. La SFC certifica
el **IBC**; el límite se deriva de la ley, no de la tasa particular pactada con el cliente.
Ver [explicación oficial de tasas de la SFC](https://www.superfinanciera.gov.co/preguntas-frecuentes/12/12-tasas-de-interes/).

Para consumo y ordinario se consultan certificaciones mensuales. La nota de la página 5
del PDF menciona periodicidad trimestral; no debe generalizarse a esta modalidad.
Por ejemplo, la [Resolución 1908 de 2026 y su comunicado](https://www.superfinanciera.gov.co/publicaciones/10116342/superfinanciera-certifica-el-interes-bancario-corriente/)
cubren del 1 al 31 de diciembre de 2026. El sistema guarda modalidad, vigencia y fuente;
no extrapola una tasa a períodos sin certificación.

Cobrar por encima del límite puede implicar restitución del exceso con una sanción por
igual monto y sanciones administrativas para entidades vigiladas, según el
[artículo 72 de la Ley 45 de 1990](https://apps.procuraduria.gov.co/Normograma/compilacion/docs/ley_0045_1990.htm).
También puede configurar el delito de usura, con prisión y multa conforme al artículo 305
del Código Penal; ver la [explicación de la SFC](https://www.superfinanciera.gov.co/preguntas-frecuentes/12/12-tasas-de-interes/).
El control debe considerar los conceptos que jurídicamente se reputan intereses, no
solo el nombre que se dé a una comisión; ver artículo 68 de la misma Ley 45.

## 4.2. Ejercicio práctico

### Datos y fórmula de cuota fija

```text
P = 20.000.000 COP
j = 0.24 NMV → i = 0.24 / 12 = 0.02 mensual
n = 12 meses
Desembolso: 01/03/2026; primera cuota: 01/04/2026
Cuota = P × [i × (1 + i)^n] / [(1 + i)^n - 1]
Cuota regular = 1.891.191,93 COP
```

Cada fila calcula `interés = saldo_inicial × 0.02`,
`capital = cuota - interés` y `saldo_final = saldo_inicial - capital`.
Se redondea HALF_UP a centavos. La última cuota se ajusta a 1.891.191,98 COP para no
perder ni cobrar capital de más por redondeo.

La **tabla completa de doce cuotas** está en [calculos.md](calculos.md) y
[tabla_amortizacion.csv](tabla_amortizacion.csv).

| Resultado | Valor COP |
| --- | ---: |
| Capital recuperado | 20.000.000,00 |
| Costo total pedido: intereses | 2.694.303,21 |
| Total de capital e intereses | 22.694.303,21 |
| Saldo final | 0,00 |

No se incluyen seguros ni otros cargos porque el caso no los cuantifica. Los totales
asumen pagos puntuales; la mora se liquida como un escenario adicional.

### Comparación con el límite supuesto

`24 % NMV = 26,8241794563 % EA < 27,62 % EA`, por lo que cumple el límite del escenario.
El **27,62 % es un supuesto expreso del PDF**, no una certificación real vigente para
marzo de 2026 ni un valor que se deba cargar en la base operativa. No se reemplaza el
supuesto del ejercicio con la tasa vigente de diciembre.

### Cuota 6 pagada quince días después

Se supone que las cuotas 1 a 5 se pagaron oportunamente y que no hubo abonos parciales.
La cuota 6 vence el 01/09/2026; con 15 días de atraso se paga el 16/09/2026.
Su capital vencido es 1.646.396,38 COP. Se sigue la fórmula simple con mes comercial de
30 días exigida en la página 5 del PDF:

```text
i_limite_mensual = (1 + 0.2762)^(1/12) - 1 ≈ 0.02053184632526
i_mora = min(0.02 × 1.5, i_limite_mensual)
I_mora = 1646396.38 × (i_mora / 30) × 15
I_mora = 16901.78 COP
```

No se cobra sobre intereses, la cuota completa ni todo el capital pendiente. El factor
1,5 sobre la tasa del contrato es la regla del examen para la mora; no debe confundirse
con el factor legal sobre el IBC que determina el límite de usura.

Código reutilizado: [limitar_tasas y calcular_interes_simple](../aplicacion/servicios/finanzas.py).

### Asientos del desembolso y primer recaudo

Los [asientos completos](calculos.md) incluyen códigos, nombres, débito y crédito:

1. Desembolso: débito 140805 por 20.000.000 y crédito 111505 por igual valor.
2. Causación del primer mes: débito 160520 por 400.000 y crédito 410204 por igual valor.
3. Recaudo: débito 111505 por 1.891.191,93; créditos 160520 por 400.000 y 140805 por 1.491.191,93.

Se muestra la causación intermedia para explicar de dónde sale el saldo que se cancela
al recaudar. Todos los asientos están balanceados y el ingreso se reconoce una sola vez.

## Código nuevo y comprobación

[generar_informe_financiero.py](../utilidades/generar_informe_financiero.py) reutiliza el
simulador y las fórmulas financieras existentes. `resolver_ejercicio` calcula ambos casos;
`construir_asientos` prepara los tres hechos contables; `generar_informe` escribe Markdown,
CSV y evidencias. Son ejemplos calculados en memoria, no movimientos registrados en la base.

Las [pruebas del informe](../pruebas/unitarias/prueba_informe_financiero.py) comprueban
partida doble, recuperación de capital, cancelación de intereses sin duplicar ingreso
y la base y fecha correctas para la mora de la cuota 6.
