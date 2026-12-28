# Ejercicio 5. Diagnóstico, reparación y conciliación

Pendientes:

- Consultas de pagos duplicados, asientos descuadrados y créditos con más de 30 días de mora que sigan al día.
- Explicación completa de idempotencia del callback y comportamiento transaccional de la API.
- Script de reparación con auditoría, recuperación de causaciones omitidas y reversión de asientos cuando corresponda.
- Conciliación contable diaria y alertas.

Las restricciones del esquema ya previenen varios de estos fallos en operaciones ordinarias.
El diagnóstico y la reparación deberán distinguir datos históricos o importados dañados de
las operaciones nuevas protegidas por esas restricciones.
