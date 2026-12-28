# Simulador de créditos

El endpoint `POST /api/v1/loans/simulate` calcula un plan de amortización sin crear clientes,
créditos ni asientos. Su nombre se conserva exactamente como lo pide el enunciado.
Puede funcionar aunque PostgreSQL esté detenido; la configuración de conexión sigue
siendo necesaria para construir la aplicación.

## Archivos y recorrido del código

1. `aplicacion/__init__.py` registra el Blueprint `creditos` con prefijo `/api/v1` y el proveedor JSON decimal.
2. `aplicacion/rutas/creditos.py` recibe el JSON en `simular()`, llama al validador y al servicio, y devuelve la respuesta.
3. `aplicacion/validaciones/simulacion.py` convierte y comprueba los datos. Devuelve un objeto `DatosSimulacion`.
4. `aplicacion/servicios/simulacion.py` contiene la conversión de tasas, las fechas y el cálculo financiero. No consulta Flask ni PostgreSQL.
5. `aplicacion/json_decimal.py` interpreta los números decimales del JSON directamente como `Decimal`, sin pasar por `float`.

`DatosSimulacion` es una `dataclass` inmutable: agrupa los datos de entrada con nombres
y tipos definidos. No es un modelo ORM ni representa una fila guardada.

La ruta es corta porque solo coordina. Las reglas de entrada y las matemáticas están
separadas para poder probarlas y reutilizarlas al crear un crédito en el siguiente paso.
`ErrorSimulacion` representa una combinación de datos que no puede producir un plan válido;
la ruta lo convierte a un error HTTP 422 con el formato central de la aplicación.

El método `loads` mantiene el nombre de la interfaz de Flask. Rechaza constantes JSON no
válidas, como `NaN` e `Infinity`. Los importes y tasas de salida son cadenas decimales para
que un cliente JavaScript no pierda centavos al interpretar valores grandes.

## Entradas

| Campo | Regla |
| --- | --- |
| `monto` | Mayor que cero, hasta `9999999999999999.99`, máximo dos decimales. |
| `tasa` | Fracción anual no negativa, hasta `999999.999999999999`, máximo doce decimales. `0.24` significa 24 %. |
| `tipo_tasa` | `NMV` o `EA`. |
| `plazo_meses` | Entero entre 1 y 600; no acepta booleanos, cadenas ni decimales. |
| `modalidad_pago` | `cuota_fija` o `abono_constante_capital`. |
| `fecha_desembolso` | Opcional, `YYYY-MM-DD`. Si se omite, utiliza la fecha actual de Bogotá. |

Los límites de importes y tasas corresponden a los dominios del esquema SQL; también se
comprueba que la EA convertida y cada cuota quepan en esos dominios. El máximo de 600
meses es un límite operativo de esta implementación, no una condición legal del examen.
Se rechazan campos desconocidos para detectar errores de escritura.

Los campos `monto` y `tasa` admiten cadenas o números JSON. Para enviar valores exactos desde
JavaScript se recomienda usar cadenas: la precisión podría haberse perdido antes de llegar
al servidor si se construyen como números de JavaScript.

## Tasas

Para una tasa NMV anual:

```text
i_mensual = tasa / 12
EA = (1 + i_mensual)^12 - 1
```

Para una tasa efectiva anual:

```text
i_mensual = (1 + EA)^(1/12) - 1
```

Con `0.24` NMV, la mensual es `0.02` y la EA es aproximadamente `0.268241794563`.
Los cálculos utilizan un contexto local de 50 dígitos de precisión; las tasas se muestran
con doce decimales. El contexto local evita modificar la precisión de otras operaciones.

## Cuota fija

En `simular_credito`, `factor` representa `(1 + i)^n`. La cuota se calcula así:

```text
cuota = monto * i * factor / (factor - 1)
interes_del_mes = saldo_al_inicio_del_mes * i
capital_del_mes = cuota - interes_del_mes
saldo_nuevo = saldo_al_inicio_del_mes - capital_del_mes
```

La cuota regular se redondea a centavos. La última amortiza todo el saldo pendiente,
por lo que puede variar algunos centavos. Si la tasa es cero se usa `monto / plazo`,
evitando una división entre cero.

Ejemplo verificable a mano: monto 1200, tasa NMV 0.12 y tres meses.

| Cuota | Interés | Capital | Total | Saldo |
| --- | --- | --- | --- | --- |
| 1 | 12.00 | 396.03 | 408.03 | 803.97 |
| 2 | 8.04 | 399.99 | 408.03 | 403.98 |
| 3 | 4.04 | 403.98 | 408.02 | 0.00 |

## Abono constante a capital

```text
capital_base = monto / plazo
interes_del_mes = saldo_al_inicio_del_mes * i
cuota_del_mes = capital_base + interes_del_mes
```

El capital base se trunca a centavos para no cobrar capital de más. La última cuota recoge
el residuo. Con monto 1200, NMV 0.12 y tres meses, el capital es 400 cada mes; los intereses
son 12, 8 y 4, y los totales son 412, 408 y 404.

## Redondeo y fechas

- Los intereses y la cuota fija usan `ROUND_HALF_UP`: medio centavo se redondea hacia arriba.
- La suma de capital amortizado debe ser exactamente el monto y el saldo final debe ser cero.
- Los totales son la suma de los valores de las cuotas ya redondeadas.
- Se rechazan montos demasiado pequeños para generar cuotas con capital positivo a precisión de centavos. También se rechaza un plan cuya cuota fija redondeada agotaría el capital antes del plazo.
- Cada vencimiento se calcula desde el día original del desembolso. Por ejemplo: 31 de enero → 28 de febrero → 31 de marzo; en año bisiesto se utiliza 29 de febrero.
- La primera cuota vence un mes después del desembolso; no se desplazan fechas por festivos ni fines de semana en esta simulación.
- Seguro de vida y otros conceptos se muestran en cero porque el enunciado no define tarifas para simularlos; no se inventa una prima.

Simular no equivale a aprobar. Aquí no se comprueban scoring, capacidad de endeudamiento,
créditos en mora ni la certificación de usura vigente; esas validaciones corresponden al
endpoint de creación del crédito.

## Pruebas

`pruebas/unitarias/prueba_simulacion.py` verifica las matemáticas contra ejemplos calculados
a mano, conversiones de tasas, vencimientos y conservación del capital.
`pruebas/unitarias/prueba_ruta_simulacion.py` prueba la ruta sin conexión a PostgreSQL,
validaciones HTTP y precisión decimal cerca del límite de `NUMERIC(18,2)`.

Los ejemplos reutilizables están en `ejemplos/simulacion_cuota_fija.json` y
`ejemplos/simulacion_capital_constante.json`.

La aritmética usa [Decimal de Python](https://docs.python.org/3/library/decimal.html)
y la lectura JSON utiliza el [proveedor JSON de Flask](https://flask.palletsprojects.com/en/stable/api/#flask.json.provider.DefaultJSONProvider).
