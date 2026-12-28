# Registro de pagos y causación

Este paso implementa EP-3, `POST /api/v1/loans/{loan_id}/payments`, de la Parte 2.
El [extracto](extractos.md) completa los cuatro endpoints y reutiliza el cálculo de intereses sin contabilizarlo durante el GET.

## Archivos nuevos y conexiones

| Archivo | Responsabilidad |
| --- | --- |
| `aplicacion/validaciones/pagos.py` | Valida monto, canal, referencia y fecha; produce `SolicitudPago`. |
| `aplicacion/servicios/pagos.py` | Coordina la transacción, guarda pago, aplicaciones, saldo, asiento y respuesta original. |
| `aplicacion/servicios/idempotencia.py` | Normaliza los datos, calcula la huella y bloquea la referencia. |
| `aplicacion/servicios/imputacion.py` | Reparte el dinero según prioridades; es una función independiente de Flask y PostgreSQL. |
| `aplicacion/servicios/saldos.py` | Calcula cuánto queda por pagar de cada cargo descontando sus aplicaciones. |
| `aplicacion/servicios/causacion.py` | Reconoce intereses por fecha, con contabilidad, auditoría y referencias únicas. |
| `aplicacion/servicios/finanzas.py` | Convierte límites a mensual y calcula interés simple sin redondeos intermedios. |
| `utilidades/demostrar_pago.py` | Envía dos veces el mismo pago a la API local y guarda las respuestas como evidencia. |
| `ejemplos/pago_parcial.json` | Ejemplo de pago parcial por PSE. |
| `pruebas/unitarias/prueba_validacion_pagos.py` | Validación, huella, fórmulas y orden de imputación. |
| `pruebas/integracion/prueba_pagos.py` | Pagos reales en la base temporal, reintentos, simultaneidad, causación y rollback. |

Se amplió el Blueprint de créditos, se agregó `bloquear_credito()` al servicio de créditos
y se extendieron las cuentas contables. Las cinco cuentas 163705–163725 corresponden a
pagos por cuenta de clientes de consumo, categorías A–E, verificadas en el mismo catálogo
oficial. No se modificó el esquema ni se crearon nuevas migraciones.

## Recorrido de la solicitud

1. Validar el JSON y tomar la fecha de negocio en Bogotá.
2. Abrir una transacción y bloquear la combinación canal y referencia.
3. Buscar un pago existente: devolver su respuesta original si coincide la huella, o conflicto si cambian los datos.
4. Para un pago nuevo, bloquear cliente y crédito, y comprobar estado y fecha.
5. Reconocer los intereses que correspondan hasta la fecha, sin duplicar los ya registrados.
6. Obtener saldos de cargos y distribuir todo el importe.
7. Crear el asiento de recaudo, el pago y sus aplicaciones.
8. Reconstruir el saldo de capital, actualizar estado y guardar auditoría con la respuesta.
9. Confirmar todo junto. Si falla, se revierte también cualquier causación generada por esa solicitud.

## Idempotencia

La llave de negocio es `(medio_pago, referencia_pago)`, única en toda la tabla de pagos.
La misma referencia en canales distintos identifica eventos distintos. Dentro de un canal
no puede reutilizarse en otro crédito.

Los datos canónicos incluyen crédito, importe con dos decimales, canal, referencia y fecha.
La referencia se normaliza quitando espacios exteriores. `json.dumps(sort_keys=True)`
ordena los campos y SHA-256 produce la huella que se guarda en `pagos.huella_solicitud`.
La comparación detecta si un reintento contiene datos incompatibles.

`pg_advisory_xact_lock` bloquea una clave estable derivada del canal y la referencia,
incluso si el pago todavía no existe. Esto coordina también solicitudes de clientes
diferentes que intenten usar la misma referencia. Después se toman los bloqueos del cliente
y del crédito, en ese orden. La restricción única de PostgreSQL permanece como garantía adicional.
Los bloqueos de la transacción se liberan al confirmar o revertir.

La primera operación devuelve `201` y `X-Pago-Repetido: false`. Un reintento válido devuelve
`200` y `X-Pago-Repetido: true`. El cuerpo es la respuesta original guardada en la auditoría,
aunque posteriormente haya otros pagos y el saldo actual sea diferente. No se vuelve a
causar ni a cobrar nada para atender ese reintento.

Si se omite `fecha_pago`, el primer pago usa la fecha del servidor; un reintento recupera
la fecha del pago original. Así funciona también al día siguiente. Una fecha explícita
igual a la original es equivalente. Reutilizar la referencia con otro crédito, importe
o fecha devuelve `409 REFERENCIA_EN_CONFLICTO`.

Los pagos nuevos se registran solo con la fecha actual de Bogotá y después del desembolso.
La API no admite insertar pagos históricos ni alterar el orden de una historia ya contabilizada.

## Imputación y saldos

`distribuir_pago()` recibe un importe y los saldos de cargos. Ordena por:

1. Costas judiciales.
2. Seguro.
3. Interés de mora.
4. Interés corriente.
5. Capital.

Dentro de cada concepto se atiende primero el vencimiento más antiguo; el UUID resuelve
empates. Para cada cargo se aplica `min(pendiente_del_pago, saldo_del_cargo)` hasta repartir
todo el importe. `aplicaciones_pago` conserva cada porción. Un excedente sobre la deuda
reconocida se rechaza con `422`; no se descarta ni se convierte silenciosamente en otro concepto.

Los cargos reconocidos de capital futuro admiten abonos anticipados, después de cubrir
los otros conceptos reconocidos. Se atienden las cuotas de capital más próximas; no se
regenera el plan original ni se presenta como una reestructuración de plazo o cuota.
La causación posterior utiliza el capital que realmente permanece pendiente, por lo que
no se siguen cobrando intereses sobre capital ya abonado.

El saldo materializado se reconstruye como capital reconocido menos aplicaciones a capital.
El estado resulta `pagado` si no quedan cargos con saldo, `en_mora` si existe deuda vencida,
o `al_dia` en los demás casos. Un reintento puede devolver un estado anterior porque su
respuesta refleja la operación original, no una nueva consulta del préstamo.

## Causación diaria: reglas de la demo

El plan de amortización es una proyección; no implica que todo su interés ya esté causado.
La rutina reconoce días desde el siguiente al desembolso hasta la fecha de corte, incluidos
sábados, domingos y festivos. El pago del día reduce la base a partir del día siguiente.

Para el interés corriente, cada periodo va desde el desembolso o vencimiento anterior hasta
el siguiente vencimiento. Se distribuye la tasa mensual entre sus días reales. Esa es una
convención explícita de esta demo, pues el PDF no fija una base diaria para el corriente.
Un mes completo sin cambios de capital produce el interés mensual del simulador.

La base corriente excluye el capital que ya venció. Sobre ese capital vencido se calcula
mora, no interés corriente simultáneo por el mismo periodo. La mora se calcula únicamente
sobre capital pendiente vencido; no se capitalizan intereses, seguros ni costas.

```text
corriente_del_dia = capital_no_vencido * tasa_corriente_mensual / dias_del_periodo
mora_del_dia = capital_vencido * tasa_mora_mensual / 30
tasa_mora_mensual = min(tasa_corriente_contractual_mensual * 1.5, limite_mensual)
```

El límite EA se convierte a mensual antes de comparar. También limita el corriente diario
si el límite del periodo resulta inferior a la tasa contractual. Cada día usa una
certificación que cubra su fecha y modalidad. Si falta un periodo, se devuelve `503`
y se revierte la operación completa. No se prolonga una certificación vencida.
El archivo inicial solo cubre diciembre de 2026; para otras fechas se necesita cargar
la certificación oficial correspondiente. Las fechas ampliadas de las pruebas son sintéticas.

El redondeo usa diferencias de acumulados: se redondea el interés acumulado y se resta lo
ya redondeado hasta el día anterior. Por ejemplo, el interés de 1000 al 2 % mensual en un
periodo de 31 días suma exactamente 20.00, no 31 veces una cuota diaria redondeada de 0.65.
El acumulado corriente reinicia por periodo; el de mora se mantiene por cuota vencida.

Cada cargo utiliza una referencia como `interes_corriente:cuota:fecha` o
`interes_mora:cuota:fecha`, un asiento y un evento de auditoría. Un día de interés cero no
crea un cargo de importe cero. Al recalcular un periodo, las referencias existentes deben
coincidir con los importes esperados; en caso contrario se exige conciliación.

Si se detectan días de interés faltantes anteriores o iguales a un pago ya registrado,
se devuelve `409 HISTORIAL_INCONSISTENTE`: añadirlos sin revisar las imputaciones antiguas
podría alterar el orden de aplicación. La reparación auditada se resolverá en la Parte 5.
También se comprueban los cargos originales de capital y el saldo materializado antes
de aceptar dinero nuevo.

La contabilización se ejecuta al registrar pagos nuevos. La función compartida `proyectar_intereses()` también alimenta el extracto, sin generar escrituras en esa consulta. Todavía no hay un cron ni una tarea
programada instalada; el procesamiento diario independiente y la recuperación de datos
históricos se completarán en la Parte 5.

## Contabilidad

La causación de intereses debita la cuenta por cobrar de consumo, según categoría A–E,
y acredita ingreso corriente 410204 o ingreso moratorio 410238.
El recaudo debita bancos 111505 y acredita las cuentas por cobrar cubiertas. Corriente y
mora comparten la cuenta por cobrar de intereses, pero conservan conceptos y cargos separados.
Los seguros y costas ya reconocidos se cancelan contra sus cuentas por cobrar por pagos
a cuenta de clientes; recibir el dinero no vuelve a reconocer un ingreso ya causado.

El caso base del examen no establece primas ni costas. No se inventan ni cobran estos
cargos; el servicio sí puede distribuir un pago entre ellos cuando estén reconocidos.
Las cuentas y su fuente están en [fuentes_contables.md](fuentes_contables.md).

## Demostración local

Actualizar los datos auxiliares, sin modificar créditos ni registrar pagos:

```bash
uv run python -m utilidades.preparar_demostracion
```

Reiniciar Flask para cargar las rutas nuevas. Luego, en otra terminal:

```bash
uv run python -m utilidades.demostrar_pago
```

El programa lee el UUID de `documentacion/evidencias/11-credito-creado.json`, envía dos veces
`ejemplos/pago_parcial.json` a la API local y guarda el resumen y ambas respuestas en
`documentacion/evidencias/13-*`. En una primera ejecución se esperan HTTP 201 y 200;
repetir la demostración más tarde produce dos respuestas 200, sin un nuevo recaudo.
Este comando sí registra el primer pago si su referencia todavía no existe.

Se puede elegir otro crédito con `--credito UUID` y otra solicitud con `--archivo ruta`.
Para un pago distinto hay que utilizar una referencia nueva; cambiar el crédito manteniendo
la referencia anterior provoca un conflicto, como exige la llave global por canal.

## Pruebas

Las pruebas cubren orden de cinco conceptos, pagos parciales y completos, cierre,
referencias incompatibles, respuestas originales tras nuevos pagos, reintentos entre días,
simultaneidad del mismo callback y de canales distintos, referencias entre clientes,
redondeo del mes, reducción de interés por anticipos, mora, cambio de usura, fines de
semana, festivos, catálogos incompletos, inconsistencias y reversión ante fallos tardíos.

Fuentes técnicas: [bloqueos transaccionales de PostgreSQL](https://www.postgresql.org/docs/17/functions-admin.html#FUNCTIONS-ADVISORY-LOCKS)
y [certificación de diciembre de 2026 de la SFC](https://www.superfinanciera.gov.co/publicaciones/10116342/superfinanciera-certifica-el-interes-bancario-corriente/).
Las convenciones de día y de aplicación descritas aquí explican la implementación del
examen; no constituyen un motor integral de cumplimiento regulatorio.
