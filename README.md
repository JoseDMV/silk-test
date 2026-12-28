# Gestión de créditos de consumo

Implementación de la prueba técnica de Desarrollador Full Stack IA: PostgreSQL, Flask, SQLAlchemy, cálculos financieros y registro contable de partida doble.

## Preparación del entorno

Para verificar las herramientas y tomar la captura inicial:

```bash
bash utilidades/verificar_entorno.sh
```

Requisitos: uv, Docker con Compose, kind, kubectl y draw.io Desktop.

```bash
uv sync --locked
uv run python --version
uv run flask --version
uv run pytest --version
uv run ruff --version
```

`pyproject.toml` declara las dependencias. `uv.lock` fija las versiones resueltas. El entorno `.venv` se crea localmente y se excluye de Git.

PostgreSQL se ejecutará con la imagen oficial de la versión 17. No se requiere un servidor PostgreSQL instalado en la Mac.

## Base de datos local

1. Copiar `.env.example` a `.env` y reemplazar la contraseña de ejemplo por una clave local.
   Si `.env` ya existe, conservarlo; no contiene material para publicar en Git.
2. Preparar las dependencias, levantar PostgreSQL y aplicar las migraciones:

```bash
uv sync --locked
docker compose up --detach --wait base_datos
uv run alembic upgrade head
uv run python -m utilidades.verificar_base_datos
```

La base se expone únicamente en `127.0.0.1:55432`. Sus datos se conservan en un volumen de Docker.

`base_datos/001_esquema.sql` es el script de creación entregable. La migración
`0001_modelo_creditos` ejecuta ese mismo archivo; no se deben aplicar ambos manualmente
sobre la misma base. Alembic registra qué versiones están instaladas.

Para detener la base conservando sus datos:

```bash
docker compose stop base_datos
```

## API local

Con la base iniciada y migrada:

```bash
uv run flask --app 'aplicacion:crear_aplicacion()' run --host 127.0.0.1 --port 8000
```

En otra terminal:

```bash
curl -i http://127.0.0.1:8000/api/v1/salud
curl -i http://127.0.0.1:8000/api/v1/disponibilidad
```

La primera ruta comprueba que Flask responde; la segunda verifica su conexión a PostgreSQL.
La aplicación usa Application Factory, un Blueprint, errores centralizados y registros JSON.
El simulador `POST /api/v1/loans/simulate` ya calcula cuota fija y abono constante a capital,
con conversión de tasas NMV y EA. `POST /api/v1/loans` crea el crédito, su plan y el asiento
de desembolso tras validar elegibilidad y usura. El registro de pagos idempotentes también está implementado; el extracto actual e histórico se consulta mediante `GET /api/v1/loans/{loan_id}/statement`.
Ver [documentación de la API](documentacion/api.md) para las respuestas, errores y ejecución con Gunicorn.

Para simular el crédito del ejercicio:

```bash
curl --silent --show-error \
  --json @ejemplos/simulacion_cuota_fija.json \
  http://127.0.0.1:8000/api/v1/loans/simulate | python3 -m json.tool
```

El [recorrido del código del simulador](documentacion/simulador.md) explica cada archivo,
las fórmulas, el redondeo y las decisiones de entrada y salida.

Los [modelos SQLAlchemy](documentacion/modelos_sqlalchemy.md) representan las doce tablas.
Para comprobar sus mapeos contra la base local:

```bash
uv run python -m utilidades.verificar_modelos
uv run alembic check
```

Los modelos no crean ni migran tablas al arrancar Flask. Alembic sigue administrando el esquema.

Para preparar y crear un crédito de demostración:

```bash
uv run python -m utilidades.preparar_demostracion
curl --silent --show-error \
  --json @ejemplos/crear_credito.json \
  http://127.0.0.1:8000/api/v1/loans | python3 -m json.tool
```

La preparación carga cuentas contables verificadas, la certificación documentada y un cliente
ficticio. La creación guarda un crédito nuevo con cada POST válido. La tasa se acepta solo
si hay certificación para la fecha; el archivo inicial cubre diciembre de 2026.
Ver [creación de créditos](documentacion/creacion_creditos.md) y
[fuentes contables](documentacion/fuentes_contables.md).

La política `LIMITE_ENDEUDAMIENTO` usa `0.35` por defecto y se puede configurar en `.env`.
Es una decisión de la demo, no un porcentaje atribuido a la normativa.

Para registrar un pago parcial y repetirlo con la misma referencia:

```bash
uv run python -m utilidades.preparar_demostracion
uv run python -m utilidades.demostrar_pago
```

La demostración utiliza el crédito guardado en `documentacion/evidencias/11-credito-creado.json`.
La primera solicitud registra el pago; la segunda recupera la respuesta original sin duplicarlo.
El programa guarda ambas respuestas y un resumen en `documentacion/evidencias/13-*`.
Para otro crédito se puede pasar `--credito UUID`; un pago diferente necesita una referencia nueva.
Ver [pagos, causación e idempotencia](documentacion/pagos.md).

Para consultar el extracto sin modificar la base:

```bash
uv run python -m utilidades.mostrar_extracto
```

Guarda el JSON completo y un resumen en `documentacion/evidencias/15-extracto.*`.
Admite `--credito UUID` y `--fecha-corte YYYY-MM-DD`. Ver [extractos](documentacion/extractos.md).

Están implementados los cuatro endpoints del examen. Los mensajes de error
conservan el formato JSON y el inglés requerido por el enunciado.

## Verificación

```bash
uv run ruff check .
uv run ruff format --check .
uv run pytest -q
```

Las pruebas unitarias de la aplicación no necesitan PostgreSQL:

```bash
uv run pytest pruebas/unitarias -q
```

Las pruebas de integración usan PostgreSQL real. Crean bases temporales
con prefijo `creditos_pruebas_` y las eliminan al terminar; no truncan la base `creditos`.
También verifican que la migración pueda revertirse y reaplicarse en una base temporal.
Las cuentas y tasas usadas por esas pruebas son datos sintéticos, no un catálogo PUC
ni certificaciones vigentes para la aplicación.

Para regenerar el diccionario desde la base instalada:

```bash
uv run python -m utilidades.generar_diccionario
```

La base local utiliza el usuario de desarrollo de la imagen PostgreSQL. Una instalación de
producción requiere separar los permisos de migración y los de operación de la API.

## Arquitectura AWS

El [ejercicio 3](ejercicio3/respuestas.md) incluye el diseño de producción, las
respuestas de operación y un fragmento CloudFormation. No despliega recursos AWS.

- [Diagrama editable en draw.io](documentacion/diagramas/arquitectura_aws.drawio), con dos páginas.
- [Arquitectura de producción](documentacion/diagramas/arquitectura_aws.png).
- [Entrega continua y recuperación](documentacion/diagramas/operacion_recuperacion.png).
- [Fragmento CloudFormation](ejercicio3/infraestructura.yaml).
- [Reglas locales de seguridad](ejercicio3/reglas.guard).

Para validar el fragmento y el XML del diagrama:

```bash
uv tool install 'cfn-lint==1.64.0'
brew install cloudformation-guard
uv run python -m utilidades.verificar_arquitectura
```

La utilidad guarda los resultados en `documentacion/evidencias/19-*` y no llama a AWS.
La autenticación, generación de PDF y entrega continua descritas en el diseño requieren
implementación antes de usar el servicio en producción.

## Finanzas y contabilidad

El [ejercicio 4](ejercicio4/respuestas.md) responde las seis preguntas teóricas y desarrolla
el crédito de 20 millones COP, 24 % NMV y doce meses.

```bash
uv run python -m utilidades.generar_informe_financiero
```

El comando reutiliza el simulador y las fórmulas de mora sin registrar operaciones en PostgreSQL.
Genera [tabla y asientos](ejercicio4/calculos.md), el
[CSV de amortización](ejercicio4/tabla_amortizacion.csv) y las evidencias `20-*`.
El límite de 27,62 % EA corresponde exclusivamente al supuesto del enunciado.
La explicación de provisiones describe el modelo y su trazabilidad; no implementa un motor
regulatorio completo.

## Diagnóstico de cartera

Para ejecutar las consultas del ejercicio 5 y revisar causaciones pendientes sin modificar datos:

```bash
uv run python -m utilidades.diagnosticar_cartera
```

Genera un resumen y un JSON en `documentacion/evidencias/22-*`, bajo una transacción
PostgreSQL de solo lectura. Un resultado con hallazgos o cobertura incompleta termina
con código 2; consultar siempre el detalle. Las
[respuestas del ejercicio 5](ejercicio5/respuestas.md) explican las siete consultas,
la revisión de intereses y el procedimiento previsto de conciliación.
El script de reparación auditada se desarrollará en el siguiente paso.

## Respuestas del examen

- [Ejercicio 1: modelo de datos](ejercicio1/respuestas.md).
- [Ejercicio 2: implementación de la API](ejercicio2/respuestas.md).
- [Ejercicio 3: arquitectura AWS](ejercicio3/respuestas.md).
- [Ejercicio 4: finanzas y contabilidad](ejercicio4/respuestas.md).
- [Ejercicio 5: diagnóstico y reparación](ejercicio5/respuestas.md).

## Recorrido

1. Modelo de datos PostgreSQL, restricciones, índices y diagrama ER en draw.io.
2. API Flask con Application Factory, Blueprints, migraciones Alembic y pruebas.
3. Arquitectura AWS teórica y fragmentos de infraestructura como código.
4. Ejercicios financieros y contables con procedimientos reproducibles.
5. Consultas de diagnóstico, corrección de datos y conciliación con auditoría.
6. Demo local con imágenes Docker y despliegue en kind.

Los nombres internos y la documentación se escriben en español. Se conservan las rutas, nombres y requisitos de idioma definidos expresamente en el enunciado, incluidos los mensajes de error de la API en inglés.

La arquitectura AWS será un diseño de producción; la demo se ejecutará localmente. Las capturas del proceso se guardan en `documentacion/evidencias/`.

## Estado

Entorno y esquema PostgreSQL verificados. Se incluyen la migración inicial, pruebas de integridad y concurrencia, y la estructura Flask conectada a PostgreSQL con pruebas unitarias y de integración. El simulador financiero está implementado sin persistencia. Las doce tablas ya tienen modelos ORM. La creación transaccional de créditos está implementada. Los pagos idempotentes incluyen causación, imputación y contabilidad. El extracto actual e histórico está disponible mediante una consulta de lectura consistente. La arquitectura AWS está documentada con dos diagramas draw.io, fragmento IaC y validación local. Las respuestas financieras y contables incluyen cálculos reproducibles, tabla completa y asientos de ejemplo. El ejercicio 5 incluye diagnóstico SQL y revisión de intereses de solo lectura con pruebas de anomalías. La reparación auditada y la demo Docker/kind se completarán en las partes siguientes.

- [Documentación de la API](documentacion/api.md).
- [Diccionario de la base de datos](documentacion/diccionario_base_datos.md).
- [Script SQL inicial](base_datos/001_esquema.sql).
- [Decisiones del modelo](documentacion/modelo_datos.md).
- [Diagrama ER editable en draw.io](documentacion/diagramas/modelo_creditos.drawio).
- [Cartera y pagos](documentacion/diagramas/cartera_pagos.png).
- [Contabilidad y auditoría](documentacion/diagramas/contabilidad_auditoria.png).
