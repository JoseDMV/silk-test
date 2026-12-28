# Modelo de datos de créditos de consumo

Estado: esquema PostgreSQL implementado y verificado con pruebas de integración. El detalle físico se encuentra en [diccionario_base_datos.md](diccionario_base_datos.md). Las reglas de elegibilidad, tasas e imputación se implementan en los servicios de la API; las reglas de producción propuestas se identifican por separado.

El diagrama editable se encuentra en `diagramas/modelo_creditos.drawio`. Tiene dos páginas: **Cartera y pagos** y **Contabilidad y auditoría**. Los atributos mostrados son los principales; el diccionario físico se genera desde el SQL instalado y sus comentarios.

## 1. Cuota, cargo y pago

Una cuota describe lo programado: vencimiento, capital, interés, seguro y otros conceptos de la tabla de amortización. Su saldo proyectado no representa el saldo real después de pagos o atrasos.

Un cargo registra un importe reconocido como adeudado, su concepto, fecha de causación y fecha de exigibilidad. El capital se reconoce al desembolso; los intereses se registran cuando se causan. La existencia de una cuota futura no implica que ya se haya causado todo su interés.

Un pago registra el dinero recibido. Sus aplicaciones detallan cuánto cubrió de cada cargo. Por ejemplo, un pago parcial puede cubrir por completo un seguro y solo parte del interés corriente. El saldo pendiente de un cargo se obtiene restando sus aplicaciones válidas al importe reconocido.

## 2. Entidades y responsabilidades

| Entidad | Responsabilidad |
| --- | --- |
| `clientes` | Identidad, contacto, ciudad, scoring, riesgo e información para evaluar capacidad de pago. |
| `creditos` | Condiciones pactadas, estado, desembolso y datos de elegibilidad conservados al otorgar el crédito. |
| `cuotas` | Plan de amortización original. Un número de cuota no se repite dentro del mismo crédito. |
| `cargos` | Deuda reconocida por capital, intereses, seguros o costas; permite identificar causaciones faltantes. |
| `pagos` | Recepción del dinero, medio y referencia de idempotencia. |
| `aplicaciones_pago` | Distribución de cada pago entre los cargos del crédito. |
| `tasas_usura` | Límite efectivo anual por modalidad y periodo de vigencia, con referencia a su fuente. |
| `cuentas_contables` | Catálogo de cuentas, código, nombre y naturaleza. Los códigos de demostración se verificaron contra el catálogo CUIF de la SFC. |
| `asientos_contables` | Cabecera del evento contable, fecha, crédito, tipo y referencia de origen. |
| `movimientos_contables` | Líneas de débito o crédito de cada asiento, asociadas a una cuenta. |
| `provisiones_cartera` | Evaluaciones históricas de provisión con fecha, riesgo, base, método y resultado. |
| `eventos_auditoria` | Registro de operaciones y correcciones: actor, entidad, motivo y valores pertinentes antes y después. |

## 3. Relaciones principales

- Un cliente puede tener varios créditos.
- Una tasa certificada puede respaldar varios créditos dentro de su vigencia.
- Un crédito tiene cuotas, cargos, pagos y asientos contables.
- Un cargo pertenece a un crédito y puede estar asociado a una cuota de ese mismo crédito. Las costas generales pueden no tener cuota.
- Un pago tiene varias aplicaciones; cada aplicación corresponde a un cargo del mismo crédito.
- Un asiento tiene varios movimientos; cada movimiento utiliza una cuenta del catálogo.
- Los cargos y pagos hacen referencia al asiento que reconoce su evento. Cada recaudo tiene un asiento exclusivo; no se comparte entre pagos. Un asiento puede agrupar varios cargos, por ejemplo los abonos a capital programados al desembolso.
- Un crédito puede tener varias evaluaciones de provisión y eventos de auditoría a lo largo del tiempo.

## 4. Tipos y precisión

- Identificadores: `UUID`. Las claves foráneas vinculan los registros sin copiar datos personales.
- Montos COP: `NUMERIC(18,2)` en PostgreSQL y `Decimal` en Python. Se redondea en los límites definidos del cálculo y se ajusta la última cuota para cerrar el capital.
- Tasas: `NUMERIC(18,12)`, expresadas como fracción. Por ejemplo, 24 % se representa con `0.24`; una tasa nominal anual y una efectiva anual no se comparan sin convertirlas.
- Documentos, teléfonos y códigos contables: texto, para conservar ceros iniciales y caracteres válidos.
- Fechas de vencimiento y causación: `DATE`. Marcas de auditoría: `TIMESTAMPTZ`. El calendario de negocio se interpreta en `America/Bogota`.
- Valores antes/después de una corrección: `JSONB`, limitados a los campos necesarios para auditoría.
- Tipos enumerados: documento, riesgo A–E, modalidad, estado del crédito, tipo de tasa, medio de pago, concepto de cargo y tipo de asiento.

## 5. Integridad y concurrencia

### Identidad e idempotencia

`clientes` tiene una restricción única sobre tipo y número de documento. `pagos` tiene una restricción única sobre medio y referencia de pago. Así, repetir un callback PSE no agrega otro recaudo. La misma referencia con datos incompatibles devuelve un conflicto; no se acepta como si fuera el mismo pago.

`cargos` tiene una referencia de origen única por crédito. Las causaciones usan una clave estable que incluya concepto, cuota y fecha de negocio. Esto permite ejecutar nuevamente un periodo sin duplicarlo.

### Aplicación de pagos

La operación completa ocurre en una transacción. El servicio toma primero el bloqueo de canal/referencia y después bloquea cliente, crédito y cargos en un orden estable con `SELECT ... FOR UPDATE`. Los canales pueden recibir pagos simultáneamente, pero sus aplicaciones se resuelven de forma serial para ese crédito.

Las claves foráneas compuestas impiden asociar una aplicación a un pago y un cargo de créditos diferentes. Las validaciones diferidas comprueban que la suma aplicada corresponda al pago y que ningún cargo quede sobrepagado. La API rechaza un pago mayor que la deuda admitida por la operación.

El orden de imputación exigido por el enunciado es: costas judiciales, seguros, intereses de mora, intereses corrientes y capital. Dentro de cada concepto se atenderá primero el vencimiento más antiguo. Este orden se implementa explícitamente en el servicio de pagos.

### Partida doble y correcciones

Cada movimiento tiene un importe positivo en débito o en crédito, nunca en ambos. Al confirmar un asiento se exige un mínimo de dos líneas y la igualdad entre sus sumas. El esquema utiliza triggers de restricción diferidos para comprobar ese cuadre al confirmar la transacción. El asiento comienza en `borrador` y debe pasar a `confirmado` antes del commit; los asientos nuevos no pueden persistir incompletos.

Las correcciones financieras conservan el registro original y su trazabilidad mediante reversión y reemplazo cuando corresponda. Se registran el motivo y la relación entre el asiento original y el de reversión.
La migración `0002_reparacion_asientos` agrega `asiento_sustituto_id` para conservar
registros heredados que ya eran inválidos sin editar sus líneas. Solo esos registros,
con evidencia previa y un ajuste válido del mismo crédito y fecha, admiten el enlace.
Los originales sustituidos se presentan aparte y se excluyen del mayor vigente;
los asientos válidos siguen requiriendo reversión. Ver el procedimiento del ejercicio 5.

El `saldo_capital` del crédito es un valor materializado para las consultas, actualizado en la misma transacción del pago. Puede reconstruirse desde el desembolso y las aplicaciones a capital; la conciliación comprueba esa igualdad.

## 6. Reglas de la prueba y supuestos de negocio

- El scoring debe ser mayor que 600 para crear el crédito. Los clientes de demostración usan una escala de 0 a 1000 como convención del proyecto.
- La capacidad de pago se calcula a partir de ingresos, gastos y otras cuotas, con un límite configurable. Ese límite es una política de la demo, no una cifra atribuida a la normativa.
- Se conservan los valores evaluados al otorgar el crédito, para que un cambio posterior del cliente no altere la explicación de la decisión original.
- La API conserva las rutas exigidas por el PDF. Las entidades, funciones y documentación irán en español; los errores de API están en inglés por requisito expreso.
- Los otros conceptos de una cuota se guardan por separado. El caso base tiene valor cero; antes de cobrarlos se definirá una regla explícita, porque el enunciado no les asigna posición en el orden de imputación.
- La categoría de riesgo y la provisión se conservan con método y fecha. No se presenta una tabla simplificada de porcentajes como si fuera una regla regulatoria completa.
- El 27.62 % EA del ejercicio financiero es un dato de ese escenario. No se usa como tasa vigente permanente de la API.
- La vigencia de las tasas se consulta por modalidad y fecha. La certificación oficial revisada para consumo y ordinario abarca diciembre de 2026; por eso el modelo no fija una periodicidad trimestral.
- Las causaciones tienen trazabilidad por fecha de negocio. La recuperación de días omitidos incluye fines de semana y festivos sin duplicar fechas ya registradas. Las convenciones del cálculo diario y del cierre de cada período se describen en `pagos.md`.

## 7. Normalización, índices y crecimiento

La separación entre datos de clientes, condiciones del crédito, plan, deuda reconocida, recaudo y contabilidad evita repetir la misma información en cada pago. Las aplicaciones resuelven la relación muchos a muchos entre pagos y cargos.

Se crearon índices para documentos, créditos por cliente/estado, cuotas por crédito/vencimiento, cargos por crédito/concepto/fecha y movimientos por asiento/cuenta. Las claves de idempotencia son restricciones únicas, no solo validaciones de Python.

No se particionan tablas en esta demo. Con un volumen elevado se evaluaría particionar auditoría y movimientos por fecha, verificando antes el efecto sobre claves únicas y referencias.

## 8. Correspondencia con los endpoints

| Endpoint del PDF | Datos que utiliza |
| --- | --- |
| `POST /api/v1/loans/simulate` | Calculadora sin escritura en BD; usa las mismas reglas de amortización que la creación. |
| `POST /api/v1/loans` | Cliente, tasa vigente, crédito, cuotas, cargos de capital y asiento de desembolso. |
| `POST /api/v1/loans/{loan_id}/payments` | Crédito, cargos, pago, aplicaciones, asiento de recaudo y auditoría. |
| `GET /api/v1/loans/{loan_id}/statement` | Crédito, plan original, cargos reconocidos y aplicaciones, con cálculos a la fecha de consulta. |

El proceso de causación reutiliza las mismas reglas tanto en operación diaria como en la reparación histórica de la parte 5.

## Fuentes consultadas

- [PostgreSQL 17: tipos numéricos](https://www.postgresql.org/docs/17/datatype-numeric.html).
- [PostgreSQL 17: restricciones](https://www.postgresql.org/docs/17/ddl-constraints.html).
- [PostgreSQL 17: bloqueo explícito](https://www.postgresql.org/docs/17/explicit-locking.html).
- [Superfinanciera: certificación aplicable a diciembre de 2026](https://www.superfinanciera.gov.co/publicaciones/10116342/superfinanciera-certifica-el-interes-bancario-corriente/).

## Implementación física

El SQL genera automáticamente la tasa efectiva anual del crédito a partir de su tasa original y la suma de conceptos de cada cuota. El diccionario indica todas las columnas generadas. La vigencia de la certificación y su comparación con la tasa contractual se validan en el servicio de creación del crédito.

El catálogo contable se carga explícitamente con `utilidades.preparar_demostracion`, a partir de cuentas verificadas del CUIF de la SFC. Las pruebas del esquema conservan además sus cuentas sintéticas separadas. Ver [fuentes_contables.md](fuentes_contables.md).
