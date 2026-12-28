# Ejercicio 1. Modelo de datos

### 1.1. ¿Por qué NUMERIC(18,2) y no FLOAT para montos COP?

`NUMERIC(18,2)` representa cantidades decimales con dos cifras después del punto, adecuadas
para los importes definidos por el examen. `FLOAT` utiliza una aproximación binaria:
en Python, `0.1 + 0.2` produce `0.30000000000000004`, no exactamente `0.3`.
Un error así puede afectar comparaciones y acumular diferencias en cálculos repetidos.

La base usa el dominio `importe_cop` sobre `NUMERIC(18,2)` y Python usa `Decimal`.
El simulador redondea explícitamente a centavos y ajusta el último abono para que la suma
de capital sea igual al monto original. La precisión decimal no reemplaza una política
de redondeo: ambas son necesarias.

Referencias: [modelo, sección 4](../documentacion/modelo_datos.md#4-tipos-y-precisión),
[SQL](../base_datos/001_esquema.sql),
[simulador](../aplicacion/servicios/simulacion.py) y
[pruebas del esquema](../pruebas/integracion/prueba_esquema.py).

### 1.2. ¿Cómo evitar doble imputación con pagos simultáneos por PSE y corresponsal?

Cada operación debe bloquear el crédito con `SELECT ... FOR UPDATE` dentro de una
transacción. Mientras un pago calcula y aplica los saldos, otro pago del mismo crédito
espera; al continuar debe utilizar los saldos actualizados. El servicio bloquea los
cargos en un orden estable y confirma pago, aplicaciones, saldo y asiento juntos.

El esquema ya serializa escrituras financieras mediante un bloqueo de la fila del crédito.
Sus validaciones diferidas comprueban que un pago se aplique por su importe completo y que
un cargo no quede sobrepagado. Una prueba con dos pagos concurrentes de 80 sobre un cargo
de 100 verifica que solo uno pueda confirmarse.

La restricción única `(medio_pago, referencia_pago)` evita repetir un callback del mismo
canal. Eso resuelve la duplicación de un evento, mientras que los bloqueos resuelven la
competencia entre eventos diferentes. El endpoint ya devuelve el resultado
original ante una repetición idéntica y conflicto si la referencia se reutiliza con datos
incompatibles. Un bloqueo transaccional por canal y referencia coordina incluso solicitudes
de clientes diferentes antes de insertar el pago. La restricción única por sí sola no
implementa toda esa respuesta HTTP. Ver [pagos.md](../documentacion/pagos.md).

Referencias: [modelo, sección 5](../documentacion/modelo_datos.md#5-integridad-y-concurrencia),
[SQL](../base_datos/001_esquema.sql) y
[pruebas de concurrencia](../pruebas/integracion/prueba_esquema.py).

### 1.3. ¿Qué es la partida doble y cómo se refleja en el modelo? ¿Qué cuentas PUC se usarán?

Una operación contable se registra con movimientos cuya suma de débitos debe ser igual a
la suma de créditos. En el modelo, `asientos_contables` agrupa la operación y
`movimientos_contables` contiene las líneas asociadas a `cuentas_contables`.

Cada movimiento tiene un débito positivo o un crédito positivo, nunca ambos. Al confirmar
la transacción, el asiento debe estar confirmado, tener al menos dos líneas y cuadrar.
Después no se permite editarlo ni eliminarlo mediante operaciones ordinarias; una
corrección financiera se representará con reversión y reemplazo, conservando trazabilidad.

Para el caso financiero se usan, entre otras, estas cuentas del CUIF de la SFC:

- `111505`, bancos nacionales: disponible para desembolsos y recaudos.
- `140805`, cartera de consumo categoría A: capital por cobrar.
- `160520`, intereses de consumo categoría A: intereses causados por cobrar.
- `410204`, créditos de consumo: ingreso financiero por intereses.

La SFC documenta que el CUIF sustituyó el PUC financiero. Los códigos, su fuente oficial
y el alcance de esta selección están en
[fuentes_contables.md](../documentacion/fuentes_contables.md).
Las cuentas `PRUEBA_*` siguen siendo datos sintéticos exclusivos de las pruebas del esquema.

Referencias: [modelo, sección 5](../documentacion/modelo_datos.md#5-integridad-y-concurrencia),
[diccionario](../documentacion/diccionario_base_datos.md) y [SQL](../base_datos/001_esquema.sql).
