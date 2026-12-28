# Ejercicio 5. Diagnóstico, reparación y conciliación

Pendientes:

- Consultas de pagos duplicados, asientos descuadrados y créditos con más de 30 días de mora que sigan al día.
- Script de reparación con auditoría, recuperación de causaciones omitidas y reversión de asientos cuando corresponda.
- Conciliación contable diaria y alertas.

Las restricciones del esquema ya previenen varios de estos fallos en operaciones ordinarias.
El diagnóstico y la reparación deberán distinguir datos históricos o importados dañados de
las operaciones nuevas protegidas por esas restricciones.

## Idempotencia y transacciones del callback

La API identifica el evento por canal y referencia. Antes de insertar toma un bloqueo
transaccional de esa combinación, compara una huella SHA-256 de crédito, monto, canal,
referencia y fecha, y confirma pago, aplicaciones, saldos y contabilidad juntos.
La restricción única de PostgreSQL impide duplicar la referencia en el mismo canal.

El primer registro devuelve HTTP 201. Un callback idéntico devuelve HTTP 200 con la
respuesta original almacenada en la auditoría; no crea otro pago ni causa intereses otra
vez. Si cambia el importe, crédito o fecha para esa llave, devuelve HTTP 409. Al omitir
la fecha en un reintento se conserva la del registro original, incluso en otro día.

Los pagos diferentes del mismo préstamo se serializan mediante los bloqueos de cliente,
crédito y cargos. Si dos pagos de 600 intentan cubrir una deuda de 1000, uno se confirma
y el otro se rechaza al observar solo 400 pendientes. Dos callbacks del mismo pago
producen un solo registro y las respuestas 201/200.

El servicio de causación incluye fines de semana y festivos y registra una referencia
única por cuota, concepto y fecha. Detectar un historial incompleto después de un pago
requiere reparación auditada, no cambiar silenciosamente los asientos confirmados.

Código: [idempotencia.py](../aplicacion/servicios/idempotencia.py),
[pagos.py](../aplicacion/servicios/pagos.py) y
[pruebas de integración](../pruebas/integracion/prueba_pagos.py).
Las consultas de diagnóstico, el script de reparación y la conciliación diaria siguen pendientes.
