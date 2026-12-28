# Ejercicio 2. Implementación de la API

Esta parte solicita implementación. El contrato disponible está en [api.md](../documentacion/api.md)
y el recorrido del primer endpoint en [simulador.md](../documentacion/simulador.md).
Se conservan las rutas exigidas y los mensajes de error están en inglés.
Las doce tablas ya están representadas por modelos SQLAlchemy, con tipos PostgreSQL,
relaciones y campos calculados. Alembic conoce sus metadatos y comprueba que no hay
cambios de esquema pendientes. El recorrido del código está en
[modelos_sqlalchemy.md](../documentacion/modelos_sqlalchemy.md).

Están implementados los cuatro endpoints:

- `POST /api/v1/loans/simulate`: amortización sin persistencia.
- `POST /api/v1/loans`: elegibilidad, usura, cuotas y asiento de desembolso en una sola transacción.
- `POST /api/v1/loans/{loan_id}/payments`: pago parcial o completo, prioridades, idempotencia, saldos y asiento de recaudo.
- `GET /api/v1/loans/{loan_id}/statement`: extracto al corte, cuotas, pagos, capital, intereses y mora, sin registrar movimientos.

El recorrido de la creación y las decisiones de capacidad, contabilidad y concurrencia
están en [creacion_creditos.md](../documentacion/creacion_creditos.md).
La explicación de pagos y causación está en [pagos.md](../documentacion/pagos.md).
El informe actual o histórico, sus cifras y la transacción de lectura se explican en
[extractos.md](../documentacion/extractos.md). La Parte 2 cuenta con fábrica, Blueprints,
modelos, migraciones, errores centralizados en inglés, registros JSON y pruebas unitarias
y de integración. Los demás entregables del examen permanecen en sus ejercicios correspondientes.
