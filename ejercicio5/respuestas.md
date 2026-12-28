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

## 4. Script de reparación auditada

El servicio está en [reparacion.py](../aplicacion/servicios/reparacion.py) y la CLI en
[reparar_cartera.py](../utilidades/reparar_cartera.py). Procesa un crédito por transacción;
no realiza una reparación masiva silenciosa.

### Migración necesaria

```bash
uv run alembic upgrade head
uv run alembic check
```

La revisión `0002_reparacion_asientos` agrega `asiento_sustituto_id`, una referencia
opcional al mismo crédito. No agrega tablas ni edita líneas contables existentes.
El diccionario y el diagrama ER reflejan esa referencia.

Un asiento confirmado válido se conserva y se corrige con **reversión + ajuste**.
Si el registro heredado ya estaba descuadrado, invertir sus líneas también produciría
un descuadre. En ese caso se genera un ajuste balanceado desde los hechos de cartera,
se registra la evidencia en auditoría y se enlaza como sustituto. El original mantiene
su UUID, fechas, estado y movimientos; únicamente recibe esa referencia de sustitución.

PostgreSQL verifica que el original sea un registro existente e inválido, que no se
cambien sus demás campos, que el destino sea un ajuste válido del mismo crédito y fecha,
y que exista evidencia con actor y motivo. Prohíbe cadenas de sustituciones. Los registros
sustituidos permanecen inmutables y no se admiten sustituciones para evitar la reversión
de un asiento válido.

El mayor operativo excluye los originales con sustituto para no sumar dos versiones.
El diagnóstico los presenta aparte como `asientos_legados_sustituidos`, conservando sus
identificadores y el enlace al ajuste; no los presenta como nuevos asientos descuadrados
pendientes. Una consulta directa a todas las líneas históricas sin considerar sustituciones
no representa el mayor vigente.

El downgrade de esta migración se rechaza si existen sustituciones, para no eliminar su
trazabilidad. La reversión de esquema solo se comprueba sobre bases temporales vacías.

### Simular antes de aplicar

```bash
uv run python -m utilidades.reparar_cartera \
  --actor david-maza \
  --motivo "Revisión de reparación del ejercicio 5"
```

Sin `--credito`, utiliza el UUID de la evidencia del crédito de demostración. Se puede
indicar `--credito UUID` y `--fecha-corte YYYY-MM-DD`. La fecha predeterminada es la fecha
de negocio de Colombia.

La simulación ejecuta el mismo procedimiento y las comprobaciones de la aplicación,
pero **revierte la transacción al terminar**. Guarda el estado anterior, el resultado
previsto, las acciones y una huella en `documentacion/evidencias/24-reparacion-simulacion.*`.
Esta transacción toma bloqueos temporalmente; simular no equivale al diagnóstico de
solo lectura del apartado 3. Conviene ejecutarla con la misma coordinación operativa
que la reparación.

Para aplicar un plan revisado:

```bash
uv run python -m utilidades.reparar_cartera \
  --actor david-maza \
  --motivo "Revisión de reparación del ejercicio 5" \
  --aplicar \
  --huella-esperada "HUELLA_OBTENIDA_EN_LA_SIMULACION"
```

La huella incluye estado de datos, certificaciones, catálogo, corte, actor, motivo y
selecciones de duplicados. Cambiar cualquiera de ellos obliga a simular de nuevo.
No es una firma ni una aprobación externa: permite verificar que se aplica el mismo
plan revisado sobre los mismos datos. La CLI no imprime credenciales de conexión.
La aplicación guarda `24-reparacion-aplicacion.*` y confirma la transacción únicamente
si pasan las verificaciones y las restricciones diferidas.

### Pagos duplicados y soporte externo

Si hay duplicados idénticos, se necesita `--confirmaciones archivo.json` tanto al simular
como al aplicar. El [ejemplo de formato](confirmaciones_reparacion.ejemplo.json) contiene
datos ficticios y no es un soporte válido para una operación real.

La selección indica canal, referencia, UUID a conservar e identificador del soporte.
El operador debe comprobar el soporte con la pasarela: la herramienta no contacta PSE.
No se elige automáticamente el registro más antiguo. Si cambian montos o fechas, o la
referencia afecta otro crédito, se detiene para una revisión conjunta.

Los registros descartados se copian a la auditoría, incluidas sus aplicaciones y la
relación con el pago conservado. Sus asientos se cancelan mediante reversión; las filas
redundantes de pagos se retiran del auxiliar operativo. Los asientos y la evidencia
original permanecen. La reconstrucción excluye los pagos retirados.

El esquema actual ya impide esos duplicados mediante `UNIQUE`. El script no desactiva
triggers ni elimina restricciones. Un origen heredado sin esa protección requiere una
ventana de mantenimiento y restablecer la unicidad global antes de reabrir escrituras;
no se instala una restricción global desde una reparación individual de un crédito.

### Secuencia de reparación

1. Tomar los bloqueos de referencia y después de cliente/crédito, como la API. Releer los
   pagos y rechazar cambios concurrentes. Capturar hechos y calcular la huella.
2. Validar el soporte de los duplicados y decidir qué eventos permanecen.
3. Si faltan intereses, difieren sus importes o las aplicaciones son inconsistentes,
   reconstruir el historial cronológico: retirar aplicaciones, cancelar las causaciones
   previas, causar lo debido hasta cada pago y reaplicar ese pago con la prioridad vigente.
4. Reutilizar el UUID de un cargo cuando conserva la misma referencia de cuota, concepto
   y fecha. Las generaciones contables reciben referencias nuevas por lote. Las causaciones
   anteriores quedan conservadas junto con sus reversiones y los valores anteriores en auditoría.
5. Regenerar asientos desde desembolso, cargos y aplicaciones. Un asiento correcto se
   reutiliza; un asiento válido con cuentas erradas se revierte y reemplaza. Un asiento
   legado inválido se conserva con su sustituto verificado.
6. Completar la causación hasta el corte, incluidos fines de semana y festivos. Recalcular
   capital y estado desde los cargos pendientes, sin confiar en el saldo guardado.
7. Ejecutar las consultas de diagnóstico para el crédito y comparar nuevamente intereses.
   Forzar las restricciones diferidas antes de confirmar.
8. Guardar auditoría con actor, motivo, lote, fuentes, identificadores y valores anteriores
   y finales. Ante un error se revierte todo el lote, no solo la última operación.

`reparar_credito` coordina la transacción; `Reparador.reconstruir` recupera el historial;
`normalizar_asiento` decide entre conservar, revertir o sustituir. Las fórmulas de interés,
la imputación y la generación de asientos reutilizan los servicios del sistema.
La ruta ordinaria de pagos sigue rechazando históricos incompletos: solo esta operación
supervisada puede reconstruirlos de forma conjunta.

Ejemplo comprobado en pruebas: un pago heredado de 100 aplicado enteramente a capital
deja un saldo de 900 sobre un crédito de 1000. Si antes de ese pago faltaban 1,61 de
interés, la reconstrucción aplica 1,61 a interés y 98,39 a capital; el saldo correcto pasa
a **901,61**, manteniendo el mismo pago de 100. Agregar solamente el interés al final no
reproduciría esa aplicación correcta.

### Alcance y límites

El procedimiento se limita al modelo de la prueba: hasta quinientos pagos por crédito
y un historial de hasta 3660 días. No admite cortar antes del desembolso, de pagos o
cargos existentes, ni reconstruir créditos castigados sin su procedimiento específico.
Faltas de certificación, referencias conflictivas y orígenes contables ambiguos detienen
la operación. No se fabrican tasas ni se usan cuentas de ajuste arbitrarias.

Los asientos de recuperación conservan la fecha económica original y la auditoría registra
cuándo se hicieron. Esta política permite resolver el escenario del examen; no implementa
cierres contables, autorizaciones de reapertura ni reportes regulatorios reexpresados.
Para operar sobre períodos cerrados se requiere ese flujo adicional antes de usarlo.

Una segunda ejecución sobre un crédito ya corregido no agrega nuevas reversiones ni
causaciones. Tampoco reemplaza las respuestas originales de idempotencia guardadas por
la API: son evidencia de aquella solicitud, no un extracto actualizado.

## 5. Conciliación automática diaria propuesta

La reparación y el diagnóstico se ejecutan manualmente. La automatización prevista es:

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

[prueba_reparacion.py](../pruebas/integracion/prueba_reparacion.py) comprueba simulación
sin persistencia, huellas obsoletas, soporte de duplicados, reimputación histórica,
recuperación de mora, sustituciones controladas, inmutabilidad del original,
reintentos y rollback ante un fallo tardío. Las alteraciones usadas para fabricar datos
heredados inválidos se limitan a la base temporal de pruebas.
