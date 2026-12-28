# Ejercicio 4. Finanzas y contabilidad

### 4.1. ¿Qué diferencia hay entre tasa nominal y efectiva? Convertir 24 % NMV a EA

La tasa nominal anual indica cómo obtener la tasa periódica según la frecuencia de
capitalización. Una NMV de 24 % da una tasa mensual de `0.24 / 12 = 0.02`, es decir, 2 %.
La efectiva anual incluye el efecto de capitalizar esos intereses durante doce meses:

```text
EA = (1 + 0.24 / 12)^12 - 1
EA = 1.02^12 - 1
EA = 0.268241794562545318301696
EA ≈ 26.8241794563 %
```

Por eso 24 % NMV y 24 % EA no representan el mismo costo. La conversión inversa de EA a
mensual utiliza `(1 + EA)^(1/12) - 1`.

Referencias: [simulador, sección Tasas](../documentacion/simulador.md#tasas),
[convertir_tasas](../aplicacion/servicios/simulacion.py) y
[pruebas unitarias](../pruebas/unitarias/prueba_simulacion.py).

### 4.2. Otras preguntas teóricas pendientes

- Diferencia entre interés simple y compuesto y su uso en créditos de consumo.
- Asientos PUC del desembolso, causación del primer mes y primer recaudo.
- Provisión de cartera, método regulatorio aplicable y relación con el modelo.
- Tasa de usura: certificación, vigencia y consecuencias de excederla.

Las respuestas regulatorias se completarán con fuentes oficiales; no se atribuirán a
la normativa las políticas simplificadas que adopte la demo.

### 4.3. Ejercicio: 20 millones COP, 24 % NMV, 12 meses y cuota fija

El simulador ya genera la tabla completa con desembolso el 1 de marzo de 2026:

- Cuota regular: `1,891,191.93` COP.
- Última cuota ajustada: `1,891,191.98` COP.
- Total de intereses: `2,694,303.21` COP.
- Total de capital e intereses: `22,694,303.21` COP.
- Saldo final de capital: `0.00` COP.
- EA calculada: aproximadamente `26.8241794563 %`, inferior al `27.62 % EA` asumido expresamente por el ejercicio.

La cifra del 27.62 % es un supuesto del escenario, no una certificación vigente para
cualquier fecha. Los totales corresponden a las reglas de redondeo documentadas y no
incluyen primas de seguro ni otros cargos que el PDF no cuantifica.

La tabla completa y sus fechas están en
[evidencias/07-simulacion-cuota_fija.json](../documentacion/evidencias/07-simulacion-cuota_fija.json).
La entrada reproducible está en
[ejemplos/simulacion_cuota_fija.json](../ejemplos/simulacion_cuota_fija.json).

Para la mora de la cuota 6 se asume que las cinco anteriores se pagaron oportunamente.
La base es su capital vencido, `1,646,396.38` COP; no se cobra mora sobre los intereses.
Se usa la tasa corriente mensual del contrato y el límite EA supuesto en el PDF:

```text
i_corriente = 0.24 / 12 = 0.02
i_limite_mensual = (1 + 0.2762)^(1/12) - 1 ≈ 0.02053184632526
i_mora = min(0.02 * 1.5, i_limite_mensual)
interes_mora = 1646396.38 * (i_mora / 30) * 15
interes_mora = 16901.78 COP, redondeado a centavos
```

No se divide directamente la tasa EA entre doce. El cálculo está implementado en
[finanzas.py](../aplicacion/servicios/finanzas.py) y comprobado por una prueba unitaria.

**Pendientes del ejercicio:** presentar la tabla en formato de informe y documentar los
asientos de desembolso y primer recaudo con las cuentas verificadas.

### 4.4. Causación frente a caja

La contabilidad por causación reconoce el ingreso cuando se genera, aunque el cliente
no haya pagado. La contabilidad de caja lo reconoce al recibir el dinero. Confundirlas
ocultaría intereses ya ganados pero pendientes de recaudo.

En este sistema, la causación debita intereses por cobrar y acredita ingreso financiero.
Al recaudar, se debita bancos y se acredita esa cuenta por cobrar; no se vuelve a reconocer
el mismo ingreso. Los cargos, asientos y movimientos permiten separar ambos momentos.
La rutina reconoce cada día y cierra el total mensual con redondeo acumulado.
Ver [pagos.md](../documentacion/pagos.md).
