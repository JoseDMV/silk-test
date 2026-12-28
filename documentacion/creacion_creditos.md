# Creación de créditos

Este paso implementa EP-2, `POST /api/v1/loans`, de la Parte 2 del PDF.
La simulación y la creación se complementan ahora con [el registro de pagos](pagos.md).

## Archivos nuevos y modificados

| Archivo | Responsabilidad |
| --- | --- |
| `aplicacion/validaciones/creditos.py` | Valida el JSON y construye `SolicitudCredito`. Reutiliza las reglas de la simulación. |
| `aplicacion/servicios/creditos.py` | Bloquea el cliente, evalúa elegibilidad y crea el crédito completo en una transacción. |
| `aplicacion/servicios/contabilidad.py` | Comprueba las cuentas y construye un asiento cuadrado en borrador antes de confirmarlo. |
| `aplicacion/servicios/errores.py` | Define `ErrorOperacion` para comunicar fallos del servicio a la ruta. |
| `aplicacion/politicas.py` | Valida el límite de endeudamiento configurado en el servidor. |
| `aplicacion/fechas.py` | Obtiene la fecha de negocio en `America/Bogota`. |
| `datos_iniciales/cuentas_contables.json` | Subconjunto del catálogo oficial CUIF con fuente y fecha de consulta. |
| `datos_iniciales/tasas_usura.json` | Certificación documentada con modalidad y vigencia explícitas. |
| `utilidades/preparar_demostracion.py` | Carga cuentas, tasas y un cliente ficticio, sin crear créditos ni sobrescribir datos existentes incompatibles. |
| `ejemplos/crear_credito.json` | Solicitud reproducible para el cliente de demostración. |
| `pruebas/unitarias/prueba_validacion_creditos.py` | Comprueba las entradas y la configuración de capacidad. |
| `pruebas/integracion/prueba_creacion_creditos.py` | Comprueba creación, rechazo, atomicidad y solicitudes simultáneas contra PostgreSQL. |

La ruta nueva se agregó al Blueprint de `aplicacion/rutas/creditos.py`. La fábrica valida
la política de capacidad antes de aceptar solicitudes. No hay cambios de esquema ni
migraciones nuevas: se utilizan los doce modelos existentes.

## Transacción y concurrencia

La operación comienza así:

```python
with sesion.begin():
    cliente = sesion.scalar(
        select(Cliente).where(Cliente.id == solicitud.cliente_id).with_for_update()
    )
```

El código real también utiliza un contexto decimal local de 50 dígitos. `begin()` confirma
solo al terminar sin errores y revierte si se lanza una excepción. `FOR UPDATE` bloquea
la fila del cliente: otra creación para ese cliente espera y luego evalúa sus obligaciones
actualizadas. También se bloquean sus créditos en orden estable.

El orden de lectura y escritura es:

1. Bloquear el cliente y comprobar que exista y tenga scoring mayor que 600.
2. Bloquear sus créditos y comprobar estados de mora y cargos vencidos con saldo.
3. Obtener la certificación para consumo y ordinario que incluya la fecha de desembolso.
4. Reutilizar el simulador y comparar la tasa efectiva anual sin redondear con el límite.
5. Comprobar que la cuota máxima del plan quepa en la capacidad disponible.
6. Guardar el crédito, las cuotas y el asiento de desembolso.
7. Reconocer cargos de capital por cuota y registrar la evaluación en auditoría.
8. Confirmar todo junto; los triggers diferidos vuelven a comprobar el cuadre contable.

Las certificaciones y cuentas consultadas toman bloqueos compartidos para evitar cambios
administrativos mientras se registra la operación. `flush()` permite obtener UUID y
escribir líneas del asiento dentro de la transacción; no reemplaza a `commit()`.

La prueba de concurrencia envía dos solicitudes que individualmente cabrían en la capacidad,
pero que juntas la exceden: una recibe `201` y la otra `422`.
La prueba de fallo tardío provoca un error al guardar auditoría y verifica que no queden
créditos, cuotas, cargos, asientos ni movimientos parciales.

## Capacidad de endeudamiento

La demo usa `LIMITE_ENDEUDAMIENTO=0.35`, configurable mediante `.env` o la configuración
Python de la fábrica. Es una política propia, no un porcentaje impuesto por el PDF ni
atribuido a la normativa. Debe ser mayor que cero y hasta uno.

```text
obligaciones = cuotas externas declaradas + cuotas internas evaluadas
capacidad = min(
    ingresos * limite - obligaciones,
    ingresos - gastos - obligaciones
)
```

La cuota más alta del nuevo plan, incluido el ajuste final, debe ser menor o igual a esa
capacidad. Para cada crédito interno activo con capital pendiente se toma la mayor cuota
de su plan original; es una estimación conservadora que puede sobrestimar la obligación
cuando ya se pagaron cuotas de mayor valor. No se suman las doce cuotas como si fueran
una sola obligación mensual.

El crédito conserva scoring, riesgo, ingresos, gastos, cuotas externas y política evaluados.
La auditoría conserva además las cuotas internas utilizadas y la cuota máxima nueva.

## Mora y usura

Se rechaza si un préstamo del cliente está en `en_mora` o existe un cargo exigible antes
de la fecha de operación cuyo importe supere sus aplicaciones. Esto detecta deuda vencida
incluso si el estado del crédito no fue actualizado. No sustituye los diagnósticos de la
Parte 5 para datos históricos inconsistentes o causaciones faltantes.

La tasa del contrato se compara siempre en EA. Por ejemplo, `0.28` NMV no equivale a
28 % EA: debe convertirse antes de contrastarla con la certificación.
La selección usa modalidad `consumo_ordinario` y fechas inclusivas; no se toma simplemente
la última fila ni una tasa por defecto. Si falta una certificación aplicable, responde `503`.

Esta creación inmediata usa la fecha actual de Bogotá. Si se envía `fecha_desembolso`,
debe coincidir con ella; la demo no permite escoger una fecha histórica para eludir la
validación del límite vigente. Las importaciones históricas requerirían otro proceso.

El archivo inicial contiene el límite de 29.27 % EA para diciembre de 2026, respaldado
por el [comunicado de la Resolución 1908 de la SFC](https://www.superfinanciera.gov.co/publicaciones/10116342/superfinanciera-certifica-el-interes-bancario-corriente/).
Se debe incorporar la certificación correspondiente cuando cambie el periodo. El 27.62 %
EA de la Parte 4 se mantiene únicamente como supuesto de ese ejercicio.

## Contabilidad de desembolso

Para un cliente de categoría A y un desembolso de 20 millones:

| Cuenta CUIF | Débito COP | Crédito COP |
| --- | ---: | ---: |
| 140805, cartera de consumo categoría A | 20000000.00 | 0.00 |
| 111505, bancos nacionales | 0.00 | 20000000.00 |

El saldo a cobrar al cliente aumenta y el disponible en bancos disminuye. La cuenta de
capital depende de la categoría A–E guardada en la evaluación. La fuente y la relación
entre PUC y CUIF se explican en [fuentes_contables.md](fuentes_contables.md).

`registrar_asiento()` crea la cabecera en borrador, inserta las líneas, comprueba el cuadre
y marca el asiento como confirmado. No confirma la transacción por su cuenta.
Los intereses del plan no se reconocen de una vez al desembolsar: los cargos creados en
este paso son solo de capital, con vencimiento según la cuota. La causación de intereses
se realiza al registrar pagos nuevos, como se explica en [pagos.md](pagos.md).

## Preparación y ejecución local

```bash
uv run python -m utilidades.preparar_demostracion
```

Prepara 20 cuentas, la certificación de diciembre de 2026 y un cliente ficticio con UUID
`11111111-1111-4111-8111-111111111111`, scoring 750 e ingresos mensuales de 20 millones.
No crea un crédito ni borra información. Repetirlo no duplica las filas conocidas; si una
cuenta o certificación ya existe con valores incompatibles, falla en vez de sobrescribirla.
Los datos se cargan explícitamente para la demo, nunca en el arranque automático de Flask.

Con el servidor reiniciado en el puerto 8000:

```bash
curl --silent --show-error \
  --json @ejemplos/crear_credito.json \
  http://127.0.0.1:8000/api/v1/loans | python3 -m json.tool
```

La respuesta `201` contiene `credito`, `plan_pagos`, `totales` y `asiento_desembolso`.
Cada POST crea un crédito nuevo; esta ruta todavía no ofrece idempotencia. La idempotencia
exigida por el examen corresponde a los pagos y ya se encuentra implementada en ese endpoint.
Guardar el UUID devuelto para consultar y pagar ese crédito después.

El actor de auditoría se identifica como `api` en la demo. La autenticación y la asociación
con una identidad real se describirán en las consideraciones de producción de la Parte 3.
