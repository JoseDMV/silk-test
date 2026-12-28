# API de gestión de créditos

## Ejecución local

Con PostgreSQL iniciado y la migración aplicada, ejecutar desde la raíz del repositorio:

```bash
uv run flask --app 'aplicacion:crear_aplicacion()' run --host 127.0.0.1 --port 8000
```

Este servidor es para desarrollo. Para ejecutar la misma aplicación mediante Gunicorn:

```bash
uv run gunicorn --bind 127.0.0.1:8000 --no-control-socket --workers 2 wsgi:aplicacion
```

Usar uno de los dos comandos, no ambos en el mismo puerto. Detener con `Ctrl+C`.
La configuración de conexión se toma de `.env`; también se admite `DATABASE_URL`.
Ninguno de estos comandos crea tablas: esa responsabilidad corresponde a Alembic.

## Fecha de negocio y modo de evaluación

Por defecto se utiliza la fecha real de Colombia. La demo reproducible de Docker usa
`2026-12-28` y se ejecuta aparte en `http://127.0.0.1:8082`; ver
[configuración de la demo](docker.md#demo-reproducible-para-evaluación).

En ese modo, todas las respuestas incluyen `X-Modo-Demostracion: true` y
`X-Fecha-Negocio: 2026-12-28`. `/api/v1/salud` añade `modo_demostracion` y `fecha_negocio`.
Las validaciones que requieren hoy comparan contra la fecha de negocio de ese entorno.
Los mensajes de error mantienen el inglés y no se permite cambiar el reloj desde la solicitud.
La certificación conserva sus fechas originales; el modo normal continúa exigiendo
una certificación oficial vigente para cada día operado.

## Rutas implementadas

| Método | Ruta | Propósito |
| --- | --- | --- |
| GET | `/api/v1/salud` | Comprobar que el proceso responde; no consulta PostgreSQL. |
| GET | `/api/v1/disponibilidad` | Comprobar la conexión ejecutando `SELECT 1` con SQLAlchemy. |
| POST | `/api/v1/loans/simulate` | Obtener el plan completo de amortización y sus totales. |
| POST | `/api/v1/loans` | Crear un crédito con cuotas y asiento de desembolso. |
| POST | `/api/v1/loans/{loan_id}/payments` | Registrar un pago idempotente, aplicar cargos y actualizar saldo. |
| GET | `/api/v1/loans/{loan_id}/statement` | Consultar el extracto actual o histórico sin registrar movimientos. |

### Salud

```bash
curl -i http://127.0.0.1:8000/api/v1/salud
```

Respuesta `200`:

```json
{"estado": "activo"}
```

### Disponibilidad

```bash
curl -i http://127.0.0.1:8000/api/v1/disponibilidad
```

Respuesta `200`:

```json
{"estado": "disponible", "base_datos": "conectada"}
```

Si PostgreSQL no está disponible, responde `503`. Este diagnóstico verifica conectividad;
no certifica que las migraciones estén al día ni que los datos del negocio sean correctos.
La conexión y cada consulta tienen un tiempo de espera configurado de tres segundos;
la duración total de una solicitud puede incluir más de una operación.

## Simular un crédito

```bash
curl --silent --show-error \
  --json @ejemplos/simulacion_cuota_fija.json \
  http://127.0.0.1:8000/api/v1/loans/simulate | python3 -m json.tool
```

Entrada del ejemplo:

```json
{
  "monto": "20000000.00",
  "tasa": "0.24",
  "tipo_tasa": "NMV",
  "plazo_meses": 12,
  "modalidad_pago": "cuota_fija",
  "fecha_desembolso": "2026-03-01"
}
```

Devuelve `200` con tres secciones: `resumen` (condiciones y tasas convertidas),
`cuotas` (número, vencimiento, capital, intereses, seguro, otros conceptos, total y saldo)
y `totales` (capital, intereses, seguros, otros conceptos y total a pagar).
Los importes se devuelven como cadenas con dos decimales y las tasas con doce.
`cuota_regular` es la cuota fija antes del ajuste final; vale `null` en abono constante.

Para probar abono constante, cambiar el archivo por
`@ejemplos/simulacion_capital_constante.json`.
Consultar [el recorrido del código, las fórmulas y las reglas del simulador](simulador.md).

Un cuerpo malformado devuelve `400`; un tipo de contenido distinto de JSON, `415`.
Los campos faltantes, desconocidos o inválidos devuelven `422` con código `DATOS_INVALIDOS`.
Una combinación que no permite construir el plan con la precisión soportada devuelve `422`
con código `SIMULACION_INVALIDA`. Los mensajes concretos están en inglés.
La ruta no consulta ni modifica la base de datos y no realiza una aprobación de crédito.

## Crear un crédito

Preparar una vez los datos de demostración:

```bash
uv run python -m utilidades.preparar_demostracion
```

Enviar la solicitud con el servidor actualizado:

```bash
curl --silent --show-error \
  --json @ejemplos/crear_credito.json \
  http://127.0.0.1:8000/api/v1/loans | python3 -m json.tool
```

```json
{
  "cliente_id": "11111111-1111-4111-8111-111111111111",
  "monto": "20000000.00",
  "tasa": "0.24",
  "tipo_tasa": "NMV",
  "plazo_meses": 12,
  "modalidad_pago": "cuota_fija"
}
```

Los campos de simulación mantienen sus tipos y límites. `cliente_id` debe ser un UUID
existente. `monto_aprobado` es opcional y por defecto coincide con `monto`; debe ser
positivo y no superar el solicitado. La simulación de este crédito usa el monto aprobado.
`fecha_desembolso` es opcional y debe coincidir con la fecha actual de Bogotá si se envía.
No se permite cambiar la política de capacidad ni la certificación desde el JSON.

Devuelve `201` con `credito`, `plan_pagos`, `totales` y `asiento_desembolso`.
El crédito queda en `desembolsado`, con saldo igual al monto aprobado, cuotas, cargos de
capital y asiento cuadrado y confirmado. Los intereses se causan al registrar pagos; el extracto también puede proyectarlos sin contabilizarlos.
Todo se guarda en una sola transacción. Cada llamada válida crea un préstamo nuevo;
no se debe repetir un POST para volver a consultar el mismo préstamo.

| Estado | Código de error | Motivo |
| --- | --- | --- |
| 422 | `DATOS_INVALIDOS` | Campos requeridos, UUID, montos, fechas u otros datos inválidos. |
| 404 | `CLIENTE_NO_ENCONTRADO` | El cliente no existe. |
| 422 | `SCORING_INSUFICIENTE` | Scoring menor o igual a 600. |
| 422 | `CLIENTE_EN_MORA` | Estado de mora o cargos vencidos con saldo. |
| 422 | `CAPACIDAD_INSUFICIENTE` | La nueva cuota supera la capacidad evaluada. |
| 422 | `TASA_EXCEDE_USURA` | La tasa contractual convertida a EA supera el límite aplicable. |
| 422 | `SIMULACION_INVALIDA` | No se puede generar el plan con la precisión soportada. |
| 503 | `TASA_USURA_NO_DISPONIBLE` | Falta una certificación para la modalidad y fecha. |
| 503 | `CATALOGO_NO_DISPONIBLE` | Falta una cuenta contable o no permite movimientos. |
| 503 | `BASE_DATOS_NO_DISPONIBLE` | No se puede completar la operación por un fallo operativo de la base. |

Los errores conservan mensajes en inglés e identificador de solicitud. La implementación
y las políticas se explican en [creacion_creditos.md](creacion_creditos.md).

## Registrar un pago

```json
{
  "monto": "1000000.00",
  "medio_pago": "PSE",
  "referencia_pago": "DEMO-PSE-001"
}
```

Se envía a `POST /api/v1/loans/{loan_id}/payments`, sustituyendo `{loan_id}` por el UUID
real del crédito. `monto` debe ser positivo y admite dos decimales. Los canales válidos
son `PSE`, `CONSIGNACION`, `DEBITO_AUTOMATICO` y `CORRESPONSAL_BANCARIO`. La referencia
es un texto no vacío de hasta 150 caracteres; se quitan espacios exteriores y se rechazan
caracteres de control. No se aceptan campos desconocidos.

`fecha_pago` es opcional. Un pago nuevo debe usar la fecha actual de Bogotá. En un reintento
sin fecha se recupera la original; una fecha explícita igual a la original también es válida.
El servicio compara crédito, importe, canal, referencia y fecha antes de repetir una operación.

La primera respuesta es `201`; la repetición idéntica devuelve `200`, el mismo cuerpo y
el mismo UUID de pago. La cabecera `X-Pago-Repetido` indica `false` o `true`.
La respuesta contiene `pago`, `aplicaciones`, `credito` y `asiento_recaudo`, con importes
en cadenas decimales. El estado y saldo de un reintento corresponden al momento del pago
original, aunque haya operaciones posteriores.

La operación causa intereses aplicables, distribuye el pago por costas, seguros, mora,
corriente y capital, actualiza saldo y estado, y registra el asiento y la auditoría en una
transacción. No cobra intereses futuros del plan. La causación diaria y los anticipos
siguen las convenciones documentadas en [pagos.md](pagos.md).

| Estado | Código | Motivo |
| --- | --- | --- |
| 422 | `DATOS_INVALIDOS` | Campos del pago inválidos. |
| 404 | `CREDITO_NO_ENCONTRADO` | UUID de crédito inexistente; un UUID mal formado también devuelve 404. |
| 409 | `REFERENCIA_EN_CONFLICTO` | La referencia del canal ya se utilizó con datos diferentes. |
| 409 | `IDEMPOTENCIA_NO_DISPONIBLE` | Un pago histórico no conserva la respuesta original. |
| 409 | `ESTADO_NO_ADMITE_PAGO` | Crédito radicado, aprobado, castigado o ya pagado para un pago nuevo. |
| 422 | `FECHA_PAGO_INVALIDA` | Pago nuevo con una fecha distinta de la actual o anterior al desembolso. |
| 422 | `PAGO_EXCEDE_DEUDA` | El importe supera todos los cargos reconocidos pendientes. |
| 409 | `SALDO_INCONSISTENTE` | Cargos originales o saldo de capital requieren conciliación. |
| 409 | `HISTORIAL_INCONSISTENTE` | Causaciones históricas incompletas o incompatibles requieren reparación. |
| 503 | `TASA_USURA_NO_DISPONIBLE` | Falta una certificación para algún día de interés. |
| 503 | `CATALOGO_NO_DISPONIBLE` | Cuenta contable faltante o deshabilitada. |
| 503 | `BASE_DATOS_NO_DISPONIBLE` | Fallo operativo de PostgreSQL. |

Si la historia ya contiene pagos posteriores a la fecha de operación, se devuelve
`409 FECHA_PAGO_INVALIDA`. Ningún rechazo confirma aplicaciones, saldos ni asientos parciales.

Para probar un pago y su reintento sobre el crédito guardado en la evidencia de creación:

```bash
uv run python -m utilidades.demostrar_pago
```

El comando sí registra el primer pago y repite exactamente la misma solicitud; las
siguientes ejecuciones recuperan esa misma respuesta. Consultar [la demostración](pagos.md#demostración-local).

## Consultar el extracto

```text
GET /api/v1/loans/{loan_id}/statement
GET /api/v1/loans/{loan_id}/statement?fecha_corte=2026-12-28
```

`fecha_corte` es opcional y por defecto utiliza hoy en Bogotá. Debe ser una fecha válida
`YYYY-MM-DD`, no futura ni anterior al desembolso. Se rechazan parámetros desconocidos
y fechas repetidas. La consulta es de cierre de día e ignora pagos y causaciones posteriores
al corte.

Devuelve `200`, `Cache-Control: no-store` y estas secciones:

- `credito`: condiciones, capital pendiente, estado registrado y estado por saldos al corte.
- `resumen`: capital, intereses corrientes generados no cobrados, mora, seguros, costas, totales y días de mora.
- `causacion`: intereses contabilizados pendientes frente a los pendientes de contabilizar.
- `cuotas_pagadas` y `cuotas_pendientes`: valores programados, generados, aplicados, pendientes y detalle de pagos.
- `pagos`: referencias, medios y distribución de cada pago.
- `cargos_generales`: cargos no asociados a una cuota.
- `conciliacion`: coherencia del capital reconstruido con el materializado, solo para un corte actual.

No escribe cargos ni asientos, ni cambia el estado del crédito. Los intereses calculados
que todavía no estén contabilizados se identifican expresamente; no se cobran intereses
futuros del plan por incluirlos como programados.

| Estado | Código | Motivo |
| --- | --- | --- |
| 422 | `DATOS_INVALIDOS` | Parámetro desconocido, fecha inválida, repetida o futura. |
| 422 | `FECHA_CORTE_INVALIDA` | Corte anterior al desembolso. |
| 404 | `CREDITO_NO_ENCONTRADO` | Crédito inexistente; un UUID de ruta mal formado también devuelve 404. |
| 409 | `CREDITO_SIN_DESEMBOLSO` | El crédito todavía no fue desembolsado. |
| 409 | `SALDO_INCONSISTENTE` | Los cargos originales de capital no permiten reconstruir la deuda. |
| 409 | `HISTORIAL_INCONSISTENTE` | Las causaciones registradas contradicen el cálculo o hay referencias temporales incompatibles. |
| 503 | `TASA_USURA_NO_DISPONIBLE` | Falta una certificación necesaria para el periodo consultado. |
| 503 | `BASE_DATOS_NO_DISPONIBLE` | Fallo operativo al consultar PostgreSQL. |

La guía [extractos.md](extractos.md) explica las cifras, los estados, los cortes y las
banderas de conciliación. Para consultar el crédito de demostración y guardar la evidencia:

```bash
uv run python -m utilidades.mostrar_extracto
```

## Errores

Los errores HTTP, los de negocio y los inesperados comparten el siguiente formato.
Los mensajes están en inglés, conforme al enunciado; las claves propias están en español.

```json
{
  "error": {
    "codigo": "BASE_DATOS_NO_DISPONIBLE",
    "mensaje": "Database unavailable.",
    "id_solicitud": "b4f7837e-3cf6-4ebc-8c15-652e1a53f38c"
  }
}
```

| Estado HTTP | Código | Mensaje |
| --- | --- | --- |
| 404 | `NOT_FOUND` | `Not Found` |
| 405 | `METHOD_NOT_ALLOWED` | `Method Not Allowed` |
| 500 | `ERROR_INTERNO` | `Internal server error.` |
| 503 | `BASE_DATOS_NO_DISPONIBLE` | `Database unavailable.` |

El manejador central revierte operaciones pendientes de la sesión cuando ocurre un error.
Un `commit` realizado antes del error ya es permanente; los servicios de creación y pago
confirman una sola transacción al finalizar correctamente.

Las respuestas llevan la cabecera `X-Request-ID`, generada por el servidor para cada
solicitud. El mismo identificador aparece en el cuerpo de error y en los registros.
Los identificadores recibidos del cliente no se reutilizan.

## Registros

La aplicación escribe un objeto JSON por línea en la salida estándar, con fecha UTC,
nivel, evento y campos de la solicitud. Se registra el patrón de la ruta, método,
estado HTTP y duración. Los fallos incluyen el tipo de excepción, sin su mensaje interno.
No se incluyen cuerpos, parámetros de consulta, cabeceras de autorización ni valores
SQL. El servidor HTTP puede emitir sus propios mensajes de arranque aparte.

## Cobertura del enunciado

Los cuatro endpoints de la Parte 2 están implementados y sus rutas conservan los nombres
del PDF. Los requisitos teóricos de AWS, la presentación financiera y las herramientas
de reparación y conciliación se documentan en los ejercicios 3, 4 y 5 respectivamente.

## Organización

- `aplicacion/__init__.py`: función `crear_aplicacion`, configuración y registro de módulos.
- `aplicacion/extensiones.py`: instancia compartida de SQLAlchemy, inicializada por aplicación.
- `aplicacion/rutas/diagnostico.py`: Blueprint con las rutas de diagnóstico.
- `aplicacion/rutas/creditos.py`: Blueprint de simulación, creación, pagos y extractos.
- `aplicacion/validaciones/simulacion.py`: validación y conversión de entradas.
- `aplicacion/servicios/simulacion.py`: cálculos financieros y plan de amortización.
- `aplicacion/servicios/creditos.py`: elegibilidad y creación transaccional.
- `aplicacion/servicios/contabilidad.py`: construcción de asientos contables.
- `aplicacion/servicios/pagos.py`: registro transaccional de pagos.
- `aplicacion/servicios/causacion.py`: reconocimiento diario de intereses.
- `aplicacion/servicios/idempotencia.py`: normalización y control de reintentos.
- `aplicacion/servicios/extractos.py`: informe por fecha de corte sin escrituras.
- `aplicacion/json_decimal.py`: lectura de decimales JSON sin pasar por `float`.
- `aplicacion/errores.py`: formato y manejo central de errores.
- `aplicacion/registros.py`: registros JSON y seguimiento de solicitudes.
- `wsgi.py`: entrada para Gunicorn.

La fábrica permite crear instancias con configuraciones distintas, útil para las pruebas.
Los Blueprints agrupan rutas; SQLAlchemy administra conexiones y sesiones. El simulador utiliza un servicio sin persistencia. Las doce tablas ya cuentan con
[modelos ORM](modelos_sqlalchemy.md). La creación y los pagos utilizan transacciones completas;
el extracto usa una transacción de lectura consistente.

Se sigue el patrón de [Application Factory de Flask](https://flask.palletsprojects.com/en/stable/patterns/appfactories/),
el [manejo de errores de Flask](https://flask.palletsprojects.com/en/stable/errorhandling/)
y la [configuración de Flask-SQLAlchemy](https://flask-sqlalchemy.palletsprojects.com/en/stable/config/).

## Ejecución mediante Docker

La [guía de Docker](docker.md) levanta esta misma API con Gunicorn y aplica migraciones
antes de iniciar los procesos. En el host se accede por `http://127.0.0.1:8080`;
las rutas, cuerpos JSON, validaciones y códigos de respuesta son los mismos.
