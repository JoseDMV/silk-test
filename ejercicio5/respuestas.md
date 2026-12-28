# Ejercicio 5. Diagnóstico, reparación y conciliación

## 1. Queries SQL de diagnóstico

Las consultas utilizan el esquema real de la parte 1. El parámetro `:fecha_corte` es una
fecha de negocio y se envía como parámetro SQL, sin concatenarlo al texto.

| Consulta | Qué identifica |
| --- | --- |
| [pagos_duplicados.sql](consultas/pagos_duplicados.sql) | Mismo canal, referencia y monto repetidos; incluye los UUID de los registros. |
| [asientos_descuadrados.sql](consultas/asientos_descuadrados.sql) | Débitos distintos de créditos, cabeceras sin movimientos o sin confirmar. |
| [creditos_mora_mayor_30.sql](consultas/creditos_mora_mayor_30.sql) | Créditos que siguen `al_dia` con obligaciones pendientes vencidas hace más de treinta días. |
| [referencias_conflictivas.sql](consultas/referencias_conflictivas.sql) | Una referencia del mismo canal reutilizada con otro monto, crédito o fecha. |
| [capital_inconsistente.sql](consultas/capital_inconsistente.sql) | Diferencia entre capital registrado y cargos de capital menos aplicaciones; también capital cargado distinto del aprobado o cargos sobrepagados. |
| [pagos_sin_cuadre.sql](consultas/pagos_sin_cuadre.sql) | Pago distinto de sus aplicaciones, del asiento o de la entrada a bancos que utiliza esta API. |
| [cartera_vs_libro.sql](consultas/cartera_vs_libro.sql) | Capital pendiente en el auxiliar distinto del saldo de las cuentas de cartera A–E del libro. |

Las primeras tres responden directamente al diagnóstico solicitado en el PDF; las demás
aportan comprobaciones cruzadas para investigar la causa.

### Decisiones importantes de las consultas

- **No basta el monto:** dos pagos válidos pueden tener el mismo importe. La identidad
  del evento se basa en canal y referencia; no se eliminan registros por una coincidencia
  de monto o de cuota. Una referencia de PSE puede coincidir con otra de un canal distinto.
- **Pagos parciales:** para obtener la mora se resta lo realmente aplicado a cada cargo.
  Una cuota no se considera pagada solo por tener un registro de pago relacionado.
- **Más de treinta:** el filtro es `> 30`; una obligación con exactamente treinta días no
  pertenece a esa consulta. Se usa el vencimiento pendiente más antiguo, no el último pago.
- **Sin multiplicar importes:** las aplicaciones y los movimientos se agregan por separado
  antes de unirlos. Unir todas las líneas directamente puede multiplicar los montos y
  producir diferencias artificiales.
- **Cabeceras vacías:** el `LEFT JOIN` permite detectar un asiento sin movimientos.
- **Cuadrar no es suficiente:** el asiento puede tener débito igual a crédito y usar una
  cuenta incorrecta. La comparación auxiliar–mayor aporta otra comprobación, aunque no
  sustituye una revisión de todas las cuentas y conceptos.

Las restricciones actuales impiden persistir varias de estas anomalías en operaciones
ordinarias. Las consultas también sirven para revisar datos heredados o importados.
No se retiran restricciones de la base de demostración para fabricar resultados.

## 2. Evitar duplicación por callbacks de PSE

La API ya identifica el evento por canal y referencia. Antes de insertar toma un bloqueo
transaccional de esa combinación, compara una huella SHA-256 de crédito, monto, canal,
referencia y fecha, y confirma pago, aplicaciones, saldo y contabilidad en una transacción.
La restricción única `pago_referencia_unica` de PostgreSQL protege también frente a
escrituras que no pasen por la misma instancia de la API.

El primer registro devuelve HTTP 201. Un reintento idéntico devuelve HTTP 200 con la
respuesta original almacenada en auditoría, sin otro pago ni otro asiento. Cambiar el
importe, crédito o fecha para esa llave devuelve HTTP 409. Si el reintento omite la fecha,
se conserva la del registro original, incluso si llegó al día siguiente.

Los pagos diferentes del mismo préstamo se serializan mediante los bloqueos de cliente,
crédito y cargos. Si dos pagos de 600 intentan cubrir una deuda de 1000, uno se confirma
y el otro se rechaza al encontrar solo 400 pendientes.

Una futura integración específica de la pasarela debe verificar la autenticidad del callback
antes de llamar al servicio de pagos y usar su identificador estable de transacción.
Las restricciones y la idempotencia no sustituyen esa autenticación.

Código: [idempotencia.py](../aplicacion/servicios/idempotencia.py),
[pagos.py](../aplicacion/servicios/pagos.py) y
[pruebas de pagos](../pruebas/integracion/prueba_pagos.py).

## 3. Diagnóstico reproducible de solo lectura

```bash
uv run python -m utilidades.diagnosticar_cartera
```

También admite `--fecha-corte YYYY-MM-DD` y `--maximo-creditos 100`.
El corte predeterminado utiliza la fecha de Colombia; no admite fechas futuras por CLI.

El comando ejecuta las siete consultas y revisa la causación diaria esperada mediante
la misma lógica financiera del sistema. Compara cada fecha, cuota, concepto e importe
contra el cargo registrado; incluye fines de semana y festivos, sin filtro de días hábiles.
La marca `fin_de_semana` es informativa y no controla qué días se liquidan.

Archivos de salida:

- [22-diagnostico-cartera.json](../documentacion/evidencias/22-diagnostico-cartera.json): detalle de hallazgos, referencias, bases e importes.
- [22-diagnostico-cartera.txt](../documentacion/evidencias/22-diagnostico-cartera.txt): resumen legible.

### Código y consistencia de la lectura

- [diagnostico.py](../aplicacion/servicios/diagnostico.py): `diagnosticar` abre la transacción,
  ejecuta SQL y coordina la revisión; `revisar_intereses` reutiliza `proyectar_intereses`.
- [diagnosticar_cartera.py](../utilidades/diagnosticar_cartera.py): procesa los argumentos,
  conecta a PostgreSQL y guarda el reporte en disco.

La transacción utiliza `REPEATABLE READ, READ ONLY`: todas las consultas observan una
misma instantánea y PostgreSQL rechaza escrituras. La revisión no llama a
`causar_intereses`, no registra cargos y no genera asientos ni auditoría dentro de la base.
El archivo de reporte documenta la ejecución de lectura.

El estado y el saldo guardados en `creditos` son actuales. Un corte anterior filtra hechos
por fecha, pero no reconstruye versiones históricas de esos dos campos. Para comparar
esos campos con el cierre operativo se debe usar la fecha correspondiente a ese cierre;
un reporte histórico requiere interpretar esa advertencia, no corregir el saldo actual
con un resultado de una fecha antigua.

Por defecto se revisan intereses de hasta cien créditos; las consultas SQL abarcan todos
los registros del corte. Si quedan créditos sin revisar, falta una certificación o el
historial impide proyectar, el resultado es **incompleto**, nunca un falso resultado sano.
La opción permite hasta mil créditos por ejecución; para una cartera mayor hace falta
procesamiento por lotes con cobertura y corte controlados antes de automatizarla.

| Código de salida | Significado |
| --- | --- |
| 0 | Revisión completada sin hallazgos dentro de las comprobaciones implementadas. |
| 2 | Hay hallazgos o la revisión quedó incompleta. Consultar el JSON. |
| 1 | Error técnico no recuperado, como fallo de conexión o de consulta. |

El contador de hallazgos suma filas o grupos devueltos; no representa clientes únicos ni
un importe financiero agregado. Un crédito puede aparecer en varias comprobaciones.
Un resultado sin hallazgos tampoco prueba una conciliación externa con banco o pasarela.

## 4. Preparación de la reparación auditada

**El script de reparación del PDF queda para el siguiente paso.** Esta entrega construye
y prueba primero el diagnóstico; no modifica saldos ni decide qué pago debe conservarse.
El siguiente procedimiento debe partir de los hallazgos y del soporte de la operación:

1. Conservar respaldo y evidencia, definir fecha de corte y obtener el evento confirmado
   por la pasarela. Una referencia repetida por sí sola no decide cuál registro es válido.
2. Preparar un plan revisable por crédito. Verificar pagos, aplicaciones, cargos y libro;
   aislar casos ambiguos en vez de inventar importes o cuentas para cuadrarlos.
3. Bloquear en el orden de la API, revalidar lo leído y ejecutar cada reparación de forma
   transaccional e idempotente. Recalcular el capital desde aplicaciones válidas.
4. Conservar el asiento original. Para un asiento válido que deba cancelarse, emitir su
   reversión vinculada y el asiento correcto; no editar movimientos confirmados.
5. Recuperar causaciones usando las fechas reales, certificaciones aplicables y referencias
   únicas. Si ya hubo pagos posteriores, revisar la aplicación histórica antes de imputar
   cargos atrasados: crear cargos al final no reproduce necesariamente el resultado correcto.
6. Registrar actor, motivo, identificadores, valores anteriores y nuevos, y relaciones entre
   asientos. Repetir el diagnóstico y validar la conciliación después de la reparación.

Un asiento heredado que ya esté descuadrado requiere tratamiento específico: invertir
sus líneas también produciría un asiento descuadrado, que este modelo rechaza. No se
usará una cuenta arbitraria para ocultar el faltante ni se desactivarán las protecciones
en el script operativo.

## 5. Conciliación automática diaria propuesta

La ejecución de diagnóstico es manual en esta etapa. La automatización prevista es:

1. **Todos los días:** definir un corte de negocio, completar la causación diaria y esperar
   su confirmación; no usar un cron limitado a lunes–viernes.
2. **Corte consistente:** obtener pagos y aplicaciones del período, cargos y mayor dentro
   de una instantánea. Mantener una fecha de cierre y controlar pagos tardíos o retroactivos.
3. **Comprobaciones:** ejecutar los diagnósticos, comparar capital e intereses del auxiliar
   con las cuentas correspondientes y comprobar que los asientos estén completos.
4. **Fuente externa:** conciliar eventos e importes contra PSE y el banco, considerando
   liquidaciones pendientes, comisiones y diferencias de fecha. Que la base cuadre consigo
   misma no prueba que el dinero haya llegado.
5. **Resultados:** conservar un reporte con corte, ejecución, cobertura, conteos y diferencias;
   emitir métricas y alertas al equipo. Los códigos 1 y 2 deben generar una alerta, con
   distinción entre fallo técnico, revisión incompleta y diferencia financiera.
6. **Atención:** asignar responsable, soporte y plazo; no ejecutar correcciones automáticas
   de pagos ambiguos. Validar de nuevo tras una reparación aprobada.

En el diseño AWS, EventBridge Scheduler iniciaría trabajos diarios en Fargate; CloudWatch
registraría resultados y sus alarmas notificarían por SNS. Estos recursos no están
programados ni desplegados en esta entrega. El trabajo requiere control de concurrencia,
reintentos idempotentes, supervisión de ejecuciones ausentes y cobertura completa por lotes.

## 6. Pruebas del diagnóstico

[prueba_diagnostico.py](../pruebas/integracion/prueba_diagnostico.py) utiliza una base
PostgreSQL desechable con prefijo `creditos_pruebas_`. Comprueba referencias duplicadas
y conflictivas, asientos descuadrados, cuenta de capital equivocada, pagos parciales,
límite exacto de treinta días, causaciones de fin de semana y Navidad, revisión incompleta
y rechazo de escrituras por PostgreSQL.

Solo las pruebas que simulan registros heredados alteran temporalmente una restricción
o un trigger, después de verificar el nombre de esa base desechable. Restauran las
protecciones correspondientes; la base temporal se elimina al terminar. El servicio de
diagnóstico y su CLI no contienen esas operaciones.
