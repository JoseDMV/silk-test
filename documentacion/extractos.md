# Extractos de créditos

Este paso implementa EP-4, `GET /api/v1/loans/{loan_id}/statement`, y completa los cuatro
endpoints de la Parte 2 del PDF. Las Partes 3, 4 y 5 conservan sus propios entregables.

## Archivos y recorrido del código

| Archivo | Responsabilidad |
| --- | --- |
| `aplicacion/validaciones/extractos.py` | Valida la fecha de corte y rechaza parámetros desconocidos o repetidos. |
| `aplicacion/servicios/extractos.py` | Reúne cuotas, cargos, aplicaciones y pagos en una transacción de lectura y construye el informe. |
| `utilidades/mostrar_extracto.py` | Consulta la API local, guarda el JSON completo y muestra un resumen para las capturas. |
| `pruebas/unitarias/prueba_validacion_extractos.py` | Fechas, sumas por concepto y días de mora. |
| `pruebas/integracion/prueba_extractos.py` | Cortes históricos, cuotas pagadas, mora, consistencia, ausencia de escrituras y pagos simultáneos. |
| `pruebas/ayudas_api.py` y `pruebas/integracion/conftest.py` | Preparación común para las pruebas de pagos y extractos; utiliza una base temporal y tasas sintéticas. |

También se modificaron el Blueprint de créditos y el servicio de causación.
`proyectar_intereses()` contiene ahora el cálculo compartido y no inserta cargos ni asientos.
`causar_intereses()` utiliza esa proyección para registrarlos cuando corresponde durante
un pago. El extracto reutiliza el cálculo sin ejecutar su persistencia.
No se modificó el esquema ni se añadieron migraciones.

## Consulta y fecha de corte

```text
GET /api/v1/loans/{loan_id}/statement
GET /api/v1/loans/{loan_id}/statement?fecha_corte=2026-12-28
```

Sin parámetro se utiliza la fecha actual de Bogotá. La fecha debe tener formato
`YYYY-MM-DD`, no estar en el futuro ni preceder el desembolso. El corte representa el
cierre de ese día de negocio: incluye pagos y cargos con fecha menor o igual al corte,
aunque después se hayan registrado otras operaciones.

Los valores contractuales corresponden al préstamo conservado por esta implementación;
la API no ofrece modificaciones históricas de contratos. El corte no reconstruye versiones
antiguas de datos maestros modificados por procesos externos.

## Lectura consistente y sin cambios

La transacción comienza con:

```sql
SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY
```

`REPEATABLE READ` hace que todas las consultas vean la misma instantánea. Si se confirma
un pago después de comenzar la lectura, ese pago aparecerá en una consulta posterior,
no a medias dentro del informe que ya está en curso.

`READ ONLY` impide escrituras ordinarias en PostgreSQL durante la consulta. El servicio
no usa `FOR UPDATE`, no ejecuta la contabilización y no actualiza saldo, estado ni auditoría.
Las pruebas comprueban el modo real de PostgreSQL, el inventario de registros y la marca
de actualización del crédito antes y después de varios GET. También verifican que una
solicitud de pago posterior siga siendo de escritura: el modo de lectura no queda aplicado
a las siguientes transacciones del pool.

`Cache-Control: no-store` evita conservar una respuesta de saldo en la caché del cliente.
Los errores mantienen el formato JSON, los mensajes en inglés y `X-Request-ID`.

## Contenido de la respuesta

| Sección | Contenido |
| --- | --- |
| `fecha_corte` | Día de negocio consultado. |
| `credito` | Condiciones, saldo de capital reconstruido, estado registrado y estado por saldos al corte. |
| `resumen` | Capital, corriente, mora, seguros, costas, total pendiente, total vencido y días de mora. |
| `causacion` | Intereses pendientes contabilizados frente a intereses por contabilizar e indicadores de revisión. |
| `cuotas_pagadas` | Cuotas cubiertas al corte con importes originales, generados, aplicados, pendientes y pagos relacionados. |
| `cuotas_pendientes` | Cuotas pendientes, parciales o con capital anticipado. |
| `pagos` | Pagos hasta el corte, medio, referencia, asiento y detalle de cada aplicación. |
| `cargos_generales` | Costas reconocidas sin una cuota específica; también participan en el saldo total. |
| `conciliacion` | Comparación del capital reconstruido con el saldo materializado para un corte actual. |

Los importes se devuelven como cadenas decimales con dos posiciones. Los conceptos se
suman con `Decimal`. Los valores contractuales y las tasas mantienen sus precisiones
registradas; no se comparan importes mediante `float`.

## Programado, generado y aplicado

Cada cuota tiene tres vistas diferentes:

- `programado`: el plan original, incluidos intereses futuros y saldo proyectado.
- `generado_al_corte`: cargos reconocidos más el interés calculado hasta el corte, aunque una parte siga pendiente de contabilización.
- `aplicado`: pagos efectivamente destinados a sus conceptos.

`pendiente_al_corte` es generado menos aplicado. No se obtiene restando pagos al total
del plan original, porque este contiene intereses futuros que todavía no se han generado.
Los totales pendientes incluyen capital reconocido aún no vencido; `total_vencido` incluye
solo cargos con saldo cuya exigibilidad sea anterior al corte.

Una cuota se clasifica como `pagada` cuando sus cargos están cubiertos y ya llegó su
vencimiento, o cuando el préstamo completo quedó liquidado. Si el capital de una cuota
futura fue anticipado pero el préstamo sigue activo, se muestra `capital_anticipado`,
no se promete que nunca se generará interés de ese periodo. Una cuota con aplicaciones y
saldo restante es `parcial`.

## Intereses y mora

El cálculo utiliza las mismas convenciones que el servicio de pagos: periodos mensuales,
días reales para el corriente, base de treinta días para mora, redondeo acumulado y
límites de usura por fecha. Ver [pagos.md](pagos.md).

`intereses_corrientes_causados_no_cobrados` representa el interés generado pendiente al
corte. `causacion` distingue la parte contabilizada de la parte aún por registrar. Si falta
contabilización, el GET muestra el cálculo y no crea movimientos para completar el registro.
Si falta una certificación necesaria, devuelve `503`; no inventa una tasa para el informe.

`mora_liquidada_total` es el total de interés moratorio generado hasta el corte, incluido
el ya pagado. `intereses_mora_pendientes` descuenta sus aplicaciones. Los días de mora se
cuentan desde el vencimiento más antiguo que todavía tenga saldo, en días calendario.
Puede existir mora por un cargo de costas o seguro pendiente; la base del interés moratorio
sigue siendo únicamente capital vencido, no esos cargos ni intereses capitalizados.

El estado por saldos puede diferir del estado registrado, por ejemplo si el proceso de
actualización todavía no marcó un crédito vencido. Se muestran ambos sin cambiar la fila.
Este estado calculado describe la deuda al corte, no sustituye eventos de ciclo de vida
como un castigo o una reestructuración.

## Inconsistencias y conciliación

Para un corte actual, `conciliacion.saldo_capital_consistente` compara el capital reconstruido
con el materializado. Para un corte histórico es `null`: comparar el saldo del pasado con
el saldo actual no probaría una inconsistencia.

Si hay intereses faltantes correspondientes a un día de pago o anterior,
`historial_requiere_reparacion` es `true`. Las cifras se calculan sobre las aplicaciones
registradas y son provisionales respecto de una reparación: al corregir las imputaciones
históricas pueden variar. El GET no reescribe pagos antiguos. La reparación auditada
corresponde a la Parte 5.

Si los cargos originales de capital o las causaciones ya contabilizadas contradicen
las condiciones del préstamo, devuelve `409` en vez de presentar un cuadre inexistente.

## Demostración

Con el servidor reiniciado:

```bash
uv run python -m utilidades.mostrar_extracto
```

Lee el UUID guardado en `documentacion/evidencias/11-credito-creado.json`, consulta el
extracto y guarda `15-extracto.json` y `15-extracto.txt`. Solo escribe esos archivos de
evidencia; no crea operaciones financieras.

Para elegir un crédito o un corte:

```bash
uv run python -m utilidades.mostrar_extracto --credito UUID --fecha-corte 2026-12-28
```

El resumen presenta capital, intereses, mora, cantidad de pagos y detalle breve de cuotas.
El JSON conserva el informe completo y las aplicaciones de cada pago.

Fuentes: [aislamiento de transacciones de PostgreSQL](https://www.postgresql.org/docs/17/transaction-iso.html),
[modo de lectura por transacción](https://www.postgresql.org/docs/17/sql-set-transaction.html)
y [gestión de transacciones SQLAlchemy](https://docs.sqlalchemy.org/en/20/orm/session_transaction.html).
