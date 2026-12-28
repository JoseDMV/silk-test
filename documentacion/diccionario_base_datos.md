# Diccionario de la base de datos

Generado desde PostgreSQL mediante `uv run python -m utilidades.generar_diccionario`.
Incluye las tablas del negocio; `alembic_version` es metadato interno de migraciones.

Los importes están en COP. Las tasas se guardan como fracciones: `0.24` representa 24 %.
Las fechas de negocio son `DATE`; los instantes de registro utilizan `TIMESTAMPTZ`.
Las columnas generadas se calculan en PostgreSQL y no se envían en un INSERT o UPDATE.

## Dominios reutilizables

- **`importe_cop`**: `numeric(18,2)`. Monto COP exacto de 18 dígitos y dos decimales; no negativo ni NaN.
  Restricción: `CHECK (((VALUE >= (0)::numeric) AND (VALUE < 'Infinity'::numeric)))`.
- **`tasa_decimal`**: `numeric(18,12)`. Tasa exacta como fracción, con doce decimales; no negativa ni NaN.
  Restricción: `CHECK (((VALUE >= (0)::numeric) AND (VALUE < 'Infinity'::numeric)))`.

## Enumeraciones

| Tipo | Valores admitidos |
| --- | --- |
| `categoria_riesgo` | A, B, C, D, E |
| `concepto_cargo` | costas_judiciales, seguro, interes_mora, interes_corriente, capital |
| `estado_asiento` | borrador, confirmado |
| `estado_credito` | radicado, aprobado, desembolsado, al_dia, en_mora, reestructurado, castigado, pagado |
| `medio_pago` | PSE, CONSIGNACION, DEBITO_AUTOMATICO, CORRESPONSAL_BANCARIO |
| `modalidad_pago` | cuota_fija, abono_constante_capital |
| `naturaleza_contable` | debito, credito |
| `tipo_cuenta` | activo, pasivo, patrimonio, ingreso, gasto, costo, orden |
| `tipo_documento` | CC, CE, NIT, PASAPORTE |
| `tipo_evento_contable` | desembolso, causacion, recaudo, provision, ajuste, reversion |
| `tipo_tasa` | EA, NMV |

## Tablas del negocio

| Tabla | Propósito |
| --- | --- |
| `aplicaciones_pago` | Importe de un pago aplicado a un cargo del mismo crédito. |
| `asientos_contables` | Cabecera de un evento contable; solo persisten asientos confirmados y cuadrados. |
| `cargos` | Deuda reconocida por concepto, fecha y crédito; el saldo se deriva de sus aplicaciones. |
| `clientes` | Identidad, contacto e información económica actual del cliente. |
| `creditos` | Condiciones del préstamo y evaluación histórica del otorgamiento. |
| `cuentas_contables` | Catálogo de cuentas contables; los códigos se verifican antes de cargar datos. |
| `cuotas` | Plan original de amortización; sus valores no son deuda causada automáticamente. |
| `eventos_auditoria` | Registro de cambios y motivos; no admite actualización ni eliminación ordinaria. |
| `movimientos_contables` | Débitos y créditos que componen un asiento. |
| `pagos` | Dinero recibido, con referencia de idempotencia y asiento exclusivo. |
| `provisiones_cartera` | Evaluaciones históricas de pérdida estimada con método, parámetros y fuente. |
| `tasas_usura` | Límites efectivos anuales por modalidad y vigencia; conserva su fuente. |

## `aplicaciones_pago`

Importe de un pago aplicado a un cargo del mismo crédito.

| Columna | Tipo | Admite NULL | Predeterminado o cálculo | Descripción |
| --- | --- | --- | --- | --- |
| `pago_id` | `uuid` | No | — | Pago de origen de la aplicación. |
| `cargo_id` | `uuid` | No | — | Cargo que recibe la aplicación. |
| `credito_id` | `uuid` | No | — | Crédito al que pertenece el registro. |
| `importe_aplicado` | `importe_cop` | No | — | Parte del pago destinada al cargo, en COP y mayor que cero. |

Restricciones y relaciones:

- `aplicacion_cargo_mismo_credito`: `FOREIGN KEY (cargo_id, credito_id) REFERENCES cargos(id, credito_id) ON DELETE RESTRICT`.
- `aplicacion_pago_mismo_credito`: `FOREIGN KEY (pago_id, credito_id) REFERENCES pagos(id, credito_id) ON DELETE RESTRICT`.
- `aplicaciones_pago_credito_id_fkey`: `FOREIGN KEY (credito_id) REFERENCES creditos(id) ON DELETE RESTRICT`.
- `aplicaciones_pago_importe_aplicado_check`: `CHECK (((importe_aplicado)::numeric > (0)::numeric))`.
- `aplicaciones_pago_pkey`: `PRIMARY KEY (pago_id, cargo_id)`.
- `aplicaciones_validas`: `TRIGGER DEFERRABLE INITIALLY DEFERRED`.

Índices:

- `aplicaciones_pago_pkey`: `CREATE UNIQUE INDEX aplicaciones_pago_pkey ON public.aplicaciones_pago USING btree (pago_id, cargo_id)`.
- `idx_aplicaciones_cargo`: `CREATE INDEX idx_aplicaciones_cargo ON public.aplicaciones_pago USING btree (cargo_id, credito_id)`.
- `idx_aplicaciones_credito`: `CREATE INDEX idx_aplicaciones_credito ON public.aplicaciones_pago USING btree (credito_id)`.

Validaciones por trigger:

- `a_bloquear_aplicacion`: `CREATE TRIGGER a_bloquear_aplicacion BEFORE INSERT OR DELETE OR UPDATE ON public.aplicaciones_pago FOR EACH ROW EXECUTE FUNCTION bloquear_credito_operacion()`.
- `aplicaciones_validas`: `CREATE CONSTRAINT TRIGGER aplicaciones_validas AFTER INSERT OR DELETE OR UPDATE ON public.aplicaciones_pago DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION comprobar_aplicaciones()`.

## `asientos_contables`

Cabecera de un evento contable; solo persisten asientos confirmados y cuadrados.

| Columna | Tipo | Admite NULL | Predeterminado o cálculo | Descripción |
| --- | --- | --- | --- | --- |
| `id` | `uuid` | No | `gen_random_uuid()` | Identificador UUID generado por PostgreSQL cuando no se proporciona. |
| `credito_id` | `uuid` | No | — | Crédito al que pertenece el registro. |
| `tipo_evento` | `tipo_evento_contable` | No | — | Desembolso, causación, recaudo, provisión, ajuste o reversión. |
| `referencia_origen` | `character varying(200)` | No | — | Clave estable del evento, para no duplicarlo al reprocesar. |
| `fecha_contable` | `date` | No | — | Fecha de negocio del asiento. |
| `descripcion` | `text` | No | — | Descripción del evento o movimiento. |
| `estado` | `estado_asiento` | No | `'borrador'::estado_asiento` | Borrador durante el armado; debe confirmarse antes del commit y después es inmutable. |
| `asiento_revertido_id` | `uuid` | Sí | — | Asiento original del mismo crédito; requerido únicamente para una reversión. |
| `creado_en` | `timestamp with time zone` | No | `CURRENT_TIMESTAMP` | Instante de creación con zona horaria. |
| `asiento_sustituto_id` | `uuid` | Sí | — | Sustituto de un asiento heredado inválido, conservado sin editar sus líneas; el mayor utiliza el sustituto. |

Restricciones y relaciones:

- `asiento_cuadrado`: `TRIGGER DEFERRABLE INITIALLY DEFERRED`.
- `asiento_identidad_credito`: `UNIQUE (id, credito_id)`.
- `asiento_origen_unico`: `UNIQUE (credito_id, tipo_evento, referencia_origen)`.
- `asiento_reversion_mismo_credito`: `FOREIGN KEY (asiento_revertido_id, credito_id) REFERENCES asientos_contables(id, credito_id) ON DELETE RESTRICT`.
- `asiento_reversion_unica`: `UNIQUE (asiento_revertido_id)`.
- `asiento_reversion_valida`: `CHECK ((((tipo_evento = 'reversion'::tipo_evento_contable) = (asiento_revertido_id IS NOT NULL)) AND ((asiento_revertido_id IS NULL) OR (asiento_revertido_id <> id))))`.
- `asiento_sustituto_distinto`: `CHECK (((asiento_sustituto_id IS NULL) OR (asiento_sustituto_id <> id)))`.
- `asiento_sustituto_mismo_credito`: `FOREIGN KEY (asiento_sustituto_id, credito_id) REFERENCES asientos_contables(id, credito_id) ON DELETE RESTRICT`.
- `asiento_sustituto_unico`: `UNIQUE (asiento_sustituto_id)`.
- `asientos_contables_credito_id_fkey`: `FOREIGN KEY (credito_id) REFERENCES creditos(id) ON DELETE RESTRICT`.
- `asientos_contables_pkey`: `PRIMARY KEY (id)`.
- `asientos_contables_referencia_origen_check`: `CHECK ((btrim((referencia_origen)::text) <> ''::text))`.

Índices:

- `asiento_identidad_credito`: `CREATE UNIQUE INDEX asiento_identidad_credito ON public.asientos_contables USING btree (id, credito_id)`.
- `asiento_origen_unico`: `CREATE UNIQUE INDEX asiento_origen_unico ON public.asientos_contables USING btree (credito_id, tipo_evento, referencia_origen)`.
- `asiento_reversion_unica`: `CREATE UNIQUE INDEX asiento_reversion_unica ON public.asientos_contables USING btree (asiento_revertido_id)`.
- `asiento_sustituto_unico`: `CREATE UNIQUE INDEX asiento_sustituto_unico ON public.asientos_contables USING btree (asiento_sustituto_id)`.
- `asientos_contables_pkey`: `CREATE UNIQUE INDEX asientos_contables_pkey ON public.asientos_contables USING btree (id)`.
- `idx_asientos_fecha`: `CREATE INDEX idx_asientos_fecha ON public.asientos_contables USING btree (credito_id, fecha_contable)`.

Validaciones por trigger:

- `a_bloquear_asiento`: `CREATE TRIGGER a_bloquear_asiento BEFORE INSERT OR DELETE OR UPDATE ON public.asientos_contables FOR EACH ROW EXECUTE FUNCTION bloquear_credito_operacion()`.
- `asiento_cuadrado`: `CREATE CONSTRAINT TRIGGER asiento_cuadrado AFTER INSERT OR UPDATE ON public.asientos_contables DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION comprobar_cabecera_asiento()`.
- `b_proteger_asiento`: `CREATE TRIGGER b_proteger_asiento BEFORE INSERT OR DELETE OR UPDATE ON public.asientos_contables FOR EACH ROW EXECUTE FUNCTION proteger_asiento_confirmado()`.

## `cargos`

Deuda reconocida por concepto, fecha y crédito; el saldo se deriva de sus aplicaciones.

| Columna | Tipo | Admite NULL | Predeterminado o cálculo | Descripción |
| --- | --- | --- | --- | --- |
| `id` | `uuid` | No | `gen_random_uuid()` | Identificador UUID generado por PostgreSQL cuando no se proporciona. |
| `credito_id` | `uuid` | No | — | Crédito al que pertenece el registro. |
| `cuota_id` | `uuid` | Sí | — | Cuota asociada del mismo crédito; las costas generales pueden no tener cuota. |
| `asiento_id` | `uuid` | No | — | Asiento contable que reconoce el evento; debe pertenecer al mismo crédito cuando aplica. |
| `concepto` | `concepto_cargo` | No | — | Tipo de deuda reconocida; el servicio aplica el orden definido por el enunciado. |
| `referencia_origen` | `character varying(200)` | No | — | Clave estable del evento, para no duplicarlo al reprocesar. |
| `fecha_causacion` | `date` | No | — | Fecha de negocio en que se reconoce el cargo; permite recuperar días omitidos. |
| `fecha_exigibilidad` | `date` | No | — | Fecha desde la que el cargo es exigible. |
| `importe` | `importe_cop` | No | — | Importe reconocido del cargo, en COP y mayor que cero. |
| `creado_en` | `timestamp with time zone` | No | `CURRENT_TIMESTAMP` | Instante de creación con zona horaria. |

Restricciones y relaciones:

- `cargo_asiento_mismo_credito`: `FOREIGN KEY (asiento_id, credito_id) REFERENCES asientos_contables(id, credito_id) ON DELETE RESTRICT`.
- `cargo_cuota_mismo_credito`: `FOREIGN KEY (cuota_id, credito_id) REFERENCES cuotas(id, credito_id) ON DELETE RESTRICT`.
- `cargo_cuota_requerida`: `CHECK (((concepto = 'costas_judiciales'::concepto_cargo) OR (cuota_id IS NOT NULL)))`.
- `cargo_identidad_credito`: `UNIQUE (id, credito_id)`.
- `cargo_no_excedido`: `TRIGGER DEFERRABLE INITIALLY DEFERRED`.
- `cargo_origen_unico`: `UNIQUE (credito_id, referencia_origen)`.
- `cargos_credito_id_fkey`: `FOREIGN KEY (credito_id) REFERENCES creditos(id) ON DELETE RESTRICT`.
- `cargos_importe_check`: `CHECK (((importe)::numeric > (0)::numeric))`.
- `cargos_pkey`: `PRIMARY KEY (id)`.
- `cargos_referencia_origen_check`: `CHECK ((btrim((referencia_origen)::text) <> ''::text))`.

Índices:

- `cargo_identidad_credito`: `CREATE UNIQUE INDEX cargo_identidad_credito ON public.cargos USING btree (id, credito_id)`.
- `cargo_origen_unico`: `CREATE UNIQUE INDEX cargo_origen_unico ON public.cargos USING btree (credito_id, referencia_origen)`.
- `cargos_pkey`: `CREATE UNIQUE INDEX cargos_pkey ON public.cargos USING btree (id)`.
- `idx_cargos_asiento`: `CREATE INDEX idx_cargos_asiento ON public.cargos USING btree (asiento_id, credito_id)`.
- `idx_cargos_causacion`: `CREATE INDEX idx_cargos_causacion ON public.cargos USING btree (credito_id, fecha_causacion)`.
- `idx_cargos_cuota`: `CREATE INDEX idx_cargos_cuota ON public.cargos USING btree (cuota_id, credito_id)`.
- `idx_cargos_imputacion`: `CREATE INDEX idx_cargos_imputacion ON public.cargos USING btree (credito_id, concepto, fecha_exigibilidad, id)`.

Validaciones por trigger:

- `a_bloquear_cargo`: `CREATE TRIGGER a_bloquear_cargo BEFORE INSERT OR DELETE OR UPDATE ON public.cargos FOR EACH ROW EXECUTE FUNCTION bloquear_credito_operacion()`.
- `cargo_no_excedido`: `CREATE CONSTRAINT TRIGGER cargo_no_excedido AFTER INSERT OR UPDATE ON public.cargos DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION comprobar_cargo()`.

## `clientes`

Identidad, contacto e información económica actual del cliente.

| Columna | Tipo | Admite NULL | Predeterminado o cálculo | Descripción |
| --- | --- | --- | --- | --- |
| `id` | `uuid` | No | `gen_random_uuid()` | Identificador UUID generado por PostgreSQL cuando no se proporciona. |
| `tipo_documento` | `tipo_documento` | No | — | Tipo de documento: CC, CE, NIT o PASAPORTE. |
| `numero_documento` | `character varying(30)` | No | — | Documento como texto; conserva ceros iniciales y no se repite con su tipo. |
| `nombre` | `character varying(150)` | No | — | Nombre de la persona o razón social. |
| `apellidos` | `character varying(150)` | Sí | — | Apellidos; opcionales para una razón social. |
| `correo` | `character varying(254)` | Sí | — | Correo de contacto. Se exige al menos correo o teléfono no vacío. |
| `telefono` | `character varying(30)` | Sí | — | Teléfono como texto, para conservar prefijos y formato. |
| `ciudad` | `character varying(100)` | No | — | Ciudad de residencia o domicilio. |
| `scoring` | `smallint` | No | — | Puntaje actual; la demo adopta una escala de 0 a 1000. |
| `categoria_riesgo` | `categoria_riesgo` | No | — | Categoría A–E declarada para esta evaluación; el método se documenta por separado. |
| `ingresos_mensuales` | `importe_cop` | No | — | Ingresos mensuales declarados, en COP. |
| `gastos_mensuales` | `importe_cop` | No | `0` | Gastos mensuales declarados, en COP. |
| `otras_cuotas_mensuales` | `importe_cop` | No | `0` | Obligaciones mensuales externas declaradas, en COP. |
| `creado_en` | `timestamp with time zone` | No | `CURRENT_TIMESTAMP` | Instante de creación con zona horaria. |
| `actualizado_en` | `timestamp with time zone` | No | `CURRENT_TIMESTAMP` | Instante de la última actualización; se actualiza mediante trigger. |

Restricciones y relaciones:

- `cliente_contacto`: `CHECK (((NULLIF(btrim((correo)::text), ''::text) IS NOT NULL) OR (NULLIF(btrim((telefono)::text), ''::text) IS NOT NULL)))`.
- `cliente_documento_unico`: `UNIQUE (tipo_documento, numero_documento)`.
- `clientes_ciudad_check`: `CHECK ((btrim((ciudad)::text) <> ''::text))`.
- `clientes_nombre_check`: `CHECK ((btrim((nombre)::text) <> ''::text))`.
- `clientes_numero_documento_check`: `CHECK ((btrim((numero_documento)::text) <> ''::text))`.
- `clientes_pkey`: `PRIMARY KEY (id)`.
- `clientes_scoring_check`: `CHECK (((scoring >= 0) AND (scoring <= 1000)))`.

Índices:

- `cliente_documento_unico`: `CREATE UNIQUE INDEX cliente_documento_unico ON public.clientes USING btree (tipo_documento, numero_documento)`.
- `clientes_pkey`: `CREATE UNIQUE INDEX clientes_pkey ON public.clientes USING btree (id)`.

Validaciones por trigger:

- `cliente_marca_tiempo`: `CREATE TRIGGER cliente_marca_tiempo BEFORE UPDATE ON public.clientes FOR EACH ROW EXECUTE FUNCTION actualizar_marca_tiempo()`.

## `creditos`

Condiciones del préstamo y evaluación histórica del otorgamiento.

| Columna | Tipo | Admite NULL | Predeterminado o cálculo | Descripción |
| --- | --- | --- | --- | --- |
| `id` | `uuid` | No | `gen_random_uuid()` | Identificador UUID generado por PostgreSQL cuando no se proporciona. |
| `cliente_id` | `uuid` | No | — | Cliente titular del crédito. |
| `tasa_usura_id` | `uuid` | Sí | — | Certificación seleccionada al evaluar el crédito; su vigencia se valida en el servicio. |
| `monto_solicitado` | `importe_cop` | No | — | Importe solicitado en COP; debe ser mayor que cero. |
| `monto_aprobado` | `importe_cop` | Sí | — | Importe aprobado en COP; no supera lo solicitado en esta demo. |
| `tasa_original` | `tasa_decimal` | No | — | Tasa ingresada como fracción, interpretada según tipo_tasa. |
| `tipo_tasa` | `tipo_tasa` | No | — | EA para efectiva anual o NMV para nominal anual mes vencido. |
| `tasa_efectiva_anual` | `tasa_decimal` | Sí | `GENERADA:  CASE     WHEN (tipo_tasa = 'EA'::tipo_tasa) THEN (tasa_original)::numeric     ELSE (power(((1)::numeric + ((tasa_original)::numeric / (12)::numeric)), (12)::numeric) - (1)::numeric) END` | Tasa efectiva anual expresada como fracción, no como porcentaje entero. PostgreSQL la genera desde la tasa original. |
| `plazo_meses` | `smallint` | No | — | Número positivo de cuotas mensuales. |
| `modalidad_pago` | `modalidad_pago` | No | — | Cuota fija o abono constante a capital. |
| `estado` | `estado_credito` | No | `'radicado'::estado_credito` | Estado del registro según su enumeración. |
| `fecha_solicitud` | `date` | No | `((CURRENT_TIMESTAMP AT TIME ZONE 'America/Bogota'::text))::date` | Fecha de negocio de la solicitud; por defecto usa America/Bogota. |
| `fecha_aprobacion` | `date` | Sí | — | Fecha de aprobación; requerida fuera del estado radicado. |
| `fecha_desembolso` | `date` | Sí | — | Fecha del desembolso; requerida en estados activos o cerrados. |
| `saldo_capital` | `importe_cop` | No | `0` | Saldo materializado en COP; el servicio lo actualiza y la conciliación lo reconstruye. |
| `scoring_evaluado` | `smallint` | Sí | — | Puntaje conservado al otorgar el crédito; debe superar 600 fuera de radicado. |
| `riesgo_evaluado` | `categoria_riesgo` | Sí | — | Clasificación de riesgo conservada al otorgar el crédito. |
| `ingresos_evaluados` | `importe_cop` | Sí | — | Ingresos en COP usados en la decisión original. |
| `gastos_evaluados` | `importe_cop` | Sí | — | Gastos en COP usados en la decisión original. |
| `otras_cuotas_evaluadas` | `importe_cop` | Sí | — | Cuotas externas en COP usadas en la decisión original. |
| `limite_endeudamiento` | `tasa_decimal` | Sí | — | Fracción máxima de endeudamiento de la política de demo, mayor que cero y hasta uno. |
| `creado_en` | `timestamp with time zone` | No | `CURRENT_TIMESTAMP` | Instante de creación con zona horaria. |
| `actualizado_en` | `timestamp with time zone` | No | `CURRENT_TIMESTAMP` | Instante de la última actualización; se actualiza mediante trigger. |

Restricciones y relaciones:

- `credito_desembolso_requerido`: `CHECK (((estado = ANY (ARRAY['radicado'::estado_credito, 'aprobado'::estado_credito])) OR (fecha_desembolso IS NOT NULL)))`.
- `credito_evaluacion_requerida`: `CHECK (((estado = 'radicado'::estado_credito) OR ((monto_aprobado IS NOT NULL) AND (tasa_usura_id IS NOT NULL) AND (fecha_aprobacion IS NOT NULL) AND (scoring_evaluado > 600) AND (scoring_evaluado IS NOT NULL) AND (riesgo_evaluado IS NOT NULL) AND (ingresos_evaluados IS NOT NULL) AND (gastos_evaluados IS NOT NULL) AND (otras_cuotas_evaluadas IS NOT NULL) AND (limite_endeudamiento IS NOT NULL))))`.
- `credito_fechas`: `CHECK ((((fecha_aprobacion IS NULL) OR (fecha_aprobacion >= fecha_solicitud)) AND ((fecha_desembolso IS NULL) OR ((fecha_aprobacion IS NOT NULL) AND (fecha_desembolso >= fecha_aprobacion)))))`.
- `credito_monto_aprobado`: `CHECK (((monto_aprobado)::numeric <= (monto_solicitado)::numeric))`.
- `credito_saldo_capital`: `CHECK (((saldo_capital)::numeric <= COALESCE((monto_aprobado)::numeric, (0)::numeric)))`.
- `credito_saldo_sin_desembolso`: `CHECK (((fecha_desembolso IS NOT NULL) OR ((saldo_capital)::numeric = (0)::numeric)))`.
- `creditos_cliente_id_fkey`: `FOREIGN KEY (cliente_id) REFERENCES clientes(id) ON DELETE RESTRICT`.
- `creditos_limite_endeudamiento_check`: `CHECK ((((limite_endeudamiento)::numeric > (0)::numeric) AND ((limite_endeudamiento)::numeric <= (1)::numeric)))`.
- `creditos_monto_aprobado_check`: `CHECK (((monto_aprobado)::numeric > (0)::numeric))`.
- `creditos_monto_solicitado_check`: `CHECK (((monto_solicitado)::numeric > (0)::numeric))`.
- `creditos_pkey`: `PRIMARY KEY (id)`.
- `creditos_plazo_meses_check`: `CHECK ((plazo_meses > 0))`.
- `creditos_scoring_evaluado_check`: `CHECK (((scoring_evaluado >= 0) AND (scoring_evaluado <= 1000)))`.
- `creditos_tasa_usura_id_fkey`: `FOREIGN KEY (tasa_usura_id) REFERENCES tasas_usura(id) ON DELETE RESTRICT`.

Índices:

- `creditos_pkey`: `CREATE UNIQUE INDEX creditos_pkey ON public.creditos USING btree (id)`.
- `idx_creditos_cliente_estado`: `CREATE INDEX idx_creditos_cliente_estado ON public.creditos USING btree (cliente_id, estado)`.
- `idx_creditos_tasa_usura`: `CREATE INDEX idx_creditos_tasa_usura ON public.creditos USING btree (tasa_usura_id)`.

Validaciones por trigger:

- `credito_marca_tiempo`: `CREATE TRIGGER credito_marca_tiempo BEFORE UPDATE ON public.creditos FOR EACH ROW EXECUTE FUNCTION actualizar_marca_tiempo()`.

## `cuentas_contables`

Catálogo de cuentas contables; los códigos se verifican antes de cargar datos.

| Columna | Tipo | Admite NULL | Predeterminado o cálculo | Descripción |
| --- | --- | --- | --- | --- |
| `codigo` | `character varying(20)` | No | — | Código de la cuenta como texto. |
| `nombre` | `character varying(150)` | No | — | Nombre de la persona o razón social. |
| `naturaleza` | `naturaleza_contable` | No | — | Naturaleza débito o crédito de la cuenta. |
| `tipo_cuenta` | `tipo_cuenta` | No | — | Clasificación general de la cuenta contable. |
| `permite_movimiento` | `boolean` | No | `true` | Indica si la cuenta admite líneas contables. |

Restricciones y relaciones:

- `cuentas_contables_codigo_check`: `CHECK ((btrim((codigo)::text) <> ''::text))`.
- `cuentas_contables_nombre_check`: `CHECK ((btrim((nombre)::text) <> ''::text))`.
- `cuentas_contables_pkey`: `PRIMARY KEY (codigo)`.

Índices:

- `cuentas_contables_pkey`: `CREATE UNIQUE INDEX cuentas_contables_pkey ON public.cuentas_contables USING btree (codigo)`.

## `cuotas`

Plan original de amortización; sus valores no son deuda causada automáticamente.

| Columna | Tipo | Admite NULL | Predeterminado o cálculo | Descripción |
| --- | --- | --- | --- | --- |
| `id` | `uuid` | No | `gen_random_uuid()` | Identificador UUID generado por PostgreSQL cuando no se proporciona. |
| `credito_id` | `uuid` | No | — | Crédito al que pertenece el registro. |
| `numero` | `smallint` | No | — | Número positivo de cuota, único dentro del crédito. |
| `fecha_vencimiento` | `date` | No | — | Fecha de vencimiento de la cuota. |
| `abono_capital` | `importe_cop` | No | — | Capital programado de la cuota en COP. |
| `interes_corriente` | `importe_cop` | No | `0` | Interés programado de la cuota en COP; no implica causación anticipada. |
| `seguro_vida` | `importe_cop` | No | `0` | Seguro de vida deudor programado en COP. |
| `otros_conceptos` | `importe_cop` | No | `0` | Importe programado de otros conceptos; el caso base utiliza cero. |
| `valor_total` | `importe_cop` | Sí | `GENERADA: ((((abono_capital)::numeric + (interes_corriente)::numeric) + (seguro_vida)::numeric) + (otros_conceptos)::numeric)` | Suma generada de capital, interés, seguro y otros conceptos. |
| `saldo_capital_proyectado` | `importe_cop` | No | — | Saldo del plan después de esta cuota; distinto del saldo real del crédito. |

Restricciones y relaciones:

- `cuota_identidad_credito`: `UNIQUE (id, credito_id)`.
- `cuota_numero_unico`: `UNIQUE (credito_id, numero)`.
- `cuotas_abono_capital_check`: `CHECK (((abono_capital)::numeric > (0)::numeric))`.
- `cuotas_credito_id_fkey`: `FOREIGN KEY (credito_id) REFERENCES creditos(id) ON DELETE RESTRICT`.
- `cuotas_numero_check`: `CHECK ((numero > 0))`.
- `cuotas_pkey`: `PRIMARY KEY (id)`.

Índices:

- `cuota_identidad_credito`: `CREATE UNIQUE INDEX cuota_identidad_credito ON public.cuotas USING btree (id, credito_id)`.
- `cuota_numero_unico`: `CREATE UNIQUE INDEX cuota_numero_unico ON public.cuotas USING btree (credito_id, numero)`.
- `cuotas_pkey`: `CREATE UNIQUE INDEX cuotas_pkey ON public.cuotas USING btree (id)`.
- `idx_cuotas_vencimiento`: `CREATE INDEX idx_cuotas_vencimiento ON public.cuotas USING btree (credito_id, fecha_vencimiento)`.

## `eventos_auditoria`

Registro de cambios y motivos; no admite actualización ni eliminación ordinaria.

| Columna | Tipo | Admite NULL | Predeterminado o cálculo | Descripción |
| --- | --- | --- | --- | --- |
| `id` | `uuid` | No | `gen_random_uuid()` | Identificador UUID generado por PostgreSQL cuando no se proporciona. |
| `credito_id` | `uuid` | Sí | — | Crédito al que pertenece el registro. |
| `entidad` | `character varying(80)` | No | — | Nombre de la entidad afectada por la operación auditada. |
| `identificador_entidad` | `text` | No | — | Identificador de la fila afectada, conservado como texto. |
| `accion` | `character varying(80)` | No | — | Operación registrada en la auditoría. |
| `actor` | `character varying(150)` | No | — | Identidad de quien ejecutó la operación. |
| `motivo` | `text` | No | — | Razón de la operación o corrección. |
| `valores_anteriores` | `jsonb` | Sí | — | Objeto JSON con campos pertinentes antes del cambio; puede ser nulo al crear. |
| `valores_nuevos` | `jsonb` | Sí | — | Objeto JSON con campos pertinentes después del cambio; puede ser nulo al eliminar. |
| `registrado_en` | `timestamp with time zone` | No | `CURRENT_TIMESTAMP` | Instante de registro con zona horaria. |

Restricciones y relaciones:

- `auditoria_valores_objeto`: `CHECK ((((valores_anteriores IS NULL) OR (jsonb_typeof(valores_anteriores) = 'object'::text)) AND ((valores_nuevos IS NULL) OR (jsonb_typeof(valores_nuevos) = 'object'::text))))`.
- `eventos_auditoria_credito_id_fkey`: `FOREIGN KEY (credito_id) REFERENCES creditos(id) ON DELETE RESTRICT`.
- `eventos_auditoria_entidad_check`: `CHECK ((btrim((entidad)::text) <> ''::text))`.
- `eventos_auditoria_pkey`: `PRIMARY KEY (id)`.

Índices:

- `eventos_auditoria_pkey`: `CREATE UNIQUE INDEX eventos_auditoria_pkey ON public.eventos_auditoria USING btree (id)`.
- `idx_auditoria_credito_fecha`: `CREATE INDEX idx_auditoria_credito_fecha ON public.eventos_auditoria USING btree (credito_id, registrado_en)`.
- `idx_auditoria_entidad`: `CREATE INDEX idx_auditoria_entidad ON public.eventos_auditoria USING btree (entidad, identificador_entidad)`.

Validaciones por trigger:

- `auditoria_inmutable`: `CREATE TRIGGER auditoria_inmutable BEFORE DELETE OR UPDATE ON public.eventos_auditoria FOR EACH ROW EXECUTE FUNCTION proteger_auditoria()`.

## `movimientos_contables`

Débitos y créditos que componen un asiento.

| Columna | Tipo | Admite NULL | Predeterminado o cálculo | Descripción |
| --- | --- | --- | --- | --- |
| `id` | `uuid` | No | `gen_random_uuid()` | Identificador UUID generado por PostgreSQL cuando no se proporciona. |
| `asiento_id` | `uuid` | No | — | Asiento contable que reconoce el evento; debe pertenecer al mismo crédito cuando aplica. |
| `codigo_cuenta` | `character varying(20)` | No | — | Cuenta del catálogo en la que se registra la línea. |
| `debito` | `importe_cop` | No | `0` | Importe en el debe; positivo únicamente si el crédito de la línea es cero. |
| `credito` | `importe_cop` | No | `0` | Importe en el haber; positivo únicamente si el débito de la línea es cero. |
| `descripcion` | `text` | No | `''::text` | Descripción del evento o movimiento. |

Restricciones y relaciones:

- `movimiento_un_solo_lado`: `CHECK (((((debito)::numeric > (0)::numeric) AND ((credito)::numeric = (0)::numeric)) OR (((credito)::numeric > (0)::numeric) AND ((debito)::numeric = (0)::numeric))))`.
- `movimientos_contables_asiento_id_fkey`: `FOREIGN KEY (asiento_id) REFERENCES asientos_contables(id) ON DELETE RESTRICT`.
- `movimientos_contables_codigo_cuenta_fkey`: `FOREIGN KEY (codigo_cuenta) REFERENCES cuentas_contables(codigo) ON DELETE RESTRICT`.
- `movimientos_contables_pkey`: `PRIMARY KEY (id)`.
- `movimientos_cuadrados`: `TRIGGER DEFERRABLE INITIALLY DEFERRED`.

Índices:

- `idx_movimientos_asiento`: `CREATE INDEX idx_movimientos_asiento ON public.movimientos_contables USING btree (asiento_id)`.
- `idx_movimientos_cuenta`: `CREATE INDEX idx_movimientos_cuenta ON public.movimientos_contables USING btree (codigo_cuenta)`.
- `movimientos_contables_pkey`: `CREATE UNIQUE INDEX movimientos_contables_pkey ON public.movimientos_contables USING btree (id)`.

Validaciones por trigger:

- `movimientos_cuadrados`: `CREATE CONSTRAINT TRIGGER movimientos_cuadrados AFTER INSERT OR DELETE OR UPDATE ON public.movimientos_contables DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION comprobar_movimientos_asiento()`.
- `proteger_movimiento`: `CREATE TRIGGER proteger_movimiento BEFORE INSERT OR DELETE OR UPDATE ON public.movimientos_contables FOR EACH ROW EXECUTE FUNCTION proteger_movimiento_contable()`.

## `pagos`

Dinero recibido, con referencia de idempotencia y asiento exclusivo.

| Columna | Tipo | Admite NULL | Predeterminado o cálculo | Descripción |
| --- | --- | --- | --- | --- |
| `id` | `uuid` | No | `gen_random_uuid()` | Identificador UUID generado por PostgreSQL cuando no se proporciona. |
| `credito_id` | `uuid` | No | — | Crédito al que pertenece el registro. |
| `asiento_id` | `uuid` | No | — | Asiento contable que reconoce el evento; debe pertenecer al mismo crédito cuando aplica. |
| `fecha_pago` | `date` | No | — | Fecha efectiva del pago en el calendario de negocio. |
| `monto` | `importe_cop` | No | — | Dinero recibido en COP; debe aplicarse completo dentro de la transacción. |
| `medio_pago` | `medio_pago` | No | — | Canal del pago; integra la clave de idempotencia junto con su referencia. |
| `referencia_pago` | `character varying(150)` | No | — | Referencia del canal; no puede repetirse dentro del mismo medio. |
| `huella_solicitud` | `character varying(64)` | No | — | SHA-256 hexadecimal de los datos canónicos del pago para detectar reintentos incompatibles. |
| `registrado_en` | `timestamp with time zone` | No | `CURRENT_TIMESTAMP` | Instante de registro con zona horaria. |

Restricciones y relaciones:

- `pago_aplicado`: `TRIGGER DEFERRABLE INITIALLY DEFERRED`.
- `pago_asiento_mismo_credito`: `FOREIGN KEY (asiento_id, credito_id) REFERENCES asientos_contables(id, credito_id) ON DELETE RESTRICT`.
- `pago_identidad_credito`: `UNIQUE (id, credito_id)`.
- `pago_referencia_unica`: `UNIQUE (medio_pago, referencia_pago)`.
- `pagos_asiento_id_key`: `UNIQUE (asiento_id)`.
- `pagos_credito_id_fkey`: `FOREIGN KEY (credito_id) REFERENCES creditos(id) ON DELETE RESTRICT`.
- `pagos_huella_solicitud_check`: `CHECK (((huella_solicitud)::text ~ '^[a-f0-9]{64}$'::text))`.
- `pagos_monto_check`: `CHECK (((monto)::numeric > (0)::numeric))`.
- `pagos_pkey`: `PRIMARY KEY (id)`.
- `pagos_referencia_pago_check`: `CHECK ((btrim((referencia_pago)::text) <> ''::text))`.

Índices:

- `idx_pagos_credito_fecha`: `CREATE INDEX idx_pagos_credito_fecha ON public.pagos USING btree (credito_id, fecha_pago)`.
- `pago_identidad_credito`: `CREATE UNIQUE INDEX pago_identidad_credito ON public.pagos USING btree (id, credito_id)`.
- `pago_referencia_unica`: `CREATE UNIQUE INDEX pago_referencia_unica ON public.pagos USING btree (medio_pago, referencia_pago)`.
- `pagos_asiento_id_key`: `CREATE UNIQUE INDEX pagos_asiento_id_key ON public.pagos USING btree (asiento_id)`.
- `pagos_pkey`: `CREATE UNIQUE INDEX pagos_pkey ON public.pagos USING btree (id)`.

Validaciones por trigger:

- `a_bloquear_pago`: `CREATE TRIGGER a_bloquear_pago BEFORE INSERT OR DELETE OR UPDATE ON public.pagos FOR EACH ROW EXECUTE FUNCTION bloquear_credito_operacion()`.
- `pago_aplicado`: `CREATE CONSTRAINT TRIGGER pago_aplicado AFTER INSERT OR UPDATE ON public.pagos DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION comprobar_pago()`.

## `provisiones_cartera`

Evaluaciones históricas de pérdida estimada con método, parámetros y fuente.

| Columna | Tipo | Admite NULL | Predeterminado o cálculo | Descripción |
| --- | --- | --- | --- | --- |
| `id` | `uuid` | No | `gen_random_uuid()` | Identificador UUID generado por PostgreSQL cuando no se proporciona. |
| `credito_id` | `uuid` | No | — | Crédito al que pertenece el registro. |
| `asiento_id` | `uuid` | Sí | — | Asiento contable que reconoce el evento; debe pertenecer al mismo crédito cuando aplica. |
| `fecha_evaluacion` | `date` | No | — | Fecha de negocio de la evaluación de provisión. |
| `categoria_riesgo` | `categoria_riesgo` | No | — | Categoría A–E declarada para esta evaluación; el método se documenta por separado. |
| `base_expuesta` | `importe_cop` | No | — | Exposición en COP utilizada para estimar la provisión. |
| `metodo` | `character varying(100)` | No | — | Nombre del método de provisión documentado para esta evaluación. |
| `version_metodo` | `character varying(40)` | No | — | Versión del método, conservada para reproducir el cálculo. |
| `fuente` | `text` | No | — | URL o referencia documental que respalda el dato o método. |
| `parametros_calculo` | `jsonb` | No | `'{}'::jsonb` | Parámetros del cálculo como objeto JSON, sin credenciales. |
| `monto_provision` | `importe_cop` | No | — | Pérdida estimada en COP; no supera la base expuesta. |
| `creado_en` | `timestamp with time zone` | No | `CURRENT_TIMESTAMP` | Instante de creación con zona horaria. |

Restricciones y relaciones:

- `provision_asiento_mismo_credito`: `FOREIGN KEY (asiento_id, credito_id) REFERENCES asientos_contables(id, credito_id) ON DELETE RESTRICT`.
- `provision_evaluacion_unica`: `UNIQUE (credito_id, fecha_evaluacion, metodo, version_metodo)`.
- `provision_monto_valido`: `CHECK (((monto_provision)::numeric <= (base_expuesta)::numeric))`.
- `provision_parametros_objeto`: `CHECK ((jsonb_typeof(parametros_calculo) = 'object'::text))`.
- `provisiones_cartera_credito_id_fkey`: `FOREIGN KEY (credito_id) REFERENCES creditos(id) ON DELETE RESTRICT`.
- `provisiones_cartera_metodo_check`: `CHECK ((btrim((metodo)::text) <> ''::text))`.
- `provisiones_cartera_pkey`: `PRIMARY KEY (id)`.

Índices:

- `idx_provisiones_asiento`: `CREATE INDEX idx_provisiones_asiento ON public.provisiones_cartera USING btree (asiento_id, credito_id)`.
- `provision_evaluacion_unica`: `CREATE UNIQUE INDEX provision_evaluacion_unica ON public.provisiones_cartera USING btree (credito_id, fecha_evaluacion, metodo, version_metodo)`.
- `provisiones_cartera_pkey`: `CREATE UNIQUE INDEX provisiones_cartera_pkey ON public.provisiones_cartera USING btree (id)`.

## `tasas_usura`

Límites efectivos anuales por modalidad y vigencia; conserva su fuente.

| Columna | Tipo | Admite NULL | Predeterminado o cálculo | Descripción |
| --- | --- | --- | --- | --- |
| `id` | `uuid` | No | `gen_random_uuid()` | Identificador UUID generado por PostgreSQL cuando no se proporciona. |
| `modalidad_credito` | `character varying(80)` | No | — | Modalidad a la que corresponde el límite certificado. |
| `vigente_desde` | `date` | No | — | Primer día incluido en la vigencia. |
| `vigente_hasta` | `date` | No | — | Último día incluido en la vigencia. |
| `tasa_efectiva_anual` | `tasa_decimal` | No | — | Tasa efectiva anual expresada como fracción, no como porcentaje entero. |
| `fuente` | `text` | No | — | URL o referencia documental que respalda el dato o método. |
| `referencia_certificacion` | `character varying(150)` | No | — | Identificación de la certificación usada para el límite. |
| `creado_en` | `timestamp with time zone` | No | `CURRENT_TIMESTAMP` | Instante de creación con zona horaria. |

Restricciones y relaciones:

- `tasa_fechas_validas`: `CHECK ((vigente_hasta >= vigente_desde))`.
- `tasa_vigencia_sin_solapamiento`: `EXCLUDE USING gist (modalidad_credito WITH =, daterange(vigente_desde, vigente_hasta, '[]'::text) WITH &&)`.
- `tasas_usura_fuente_check`: `CHECK ((btrim(fuente) <> ''::text))`.
- `tasas_usura_modalidad_credito_check`: `CHECK ((btrim((modalidad_credito)::text) <> ''::text))`.
- `tasas_usura_pkey`: `PRIMARY KEY (id)`.

Índices:

- `tasa_vigencia_sin_solapamiento`: `CREATE INDEX tasa_vigencia_sin_solapamiento ON public.tasas_usura USING gist (modalidad_credito, daterange(vigente_desde, vigente_hasta, '[]'::text))`.
- `tasas_usura_pkey`: `CREATE UNIQUE INDEX tasas_usura_pkey ON public.tasas_usura USING btree (id)`.

## Validaciones entre registros

- El crédito se bloquea al escribir pagos, cargos, aplicaciones y asientos. Esto serializa las operaciones del mismo crédito.
- Al confirmar la transacción, cada pago debe estar aplicado por completo y ningún cargo puede estar sobrepagado.
- Un asiento empieza en borrador mientras se agregan sus líneas. Antes del commit debe pasar a confirmado, tener al menos dos líneas y cuadrar.
- Los asientos confirmados y sus movimientos no se editan. Las correcciones se realizan mediante reversión y nuevos registros.
- La auditoría admite INSERT, pero rechaza UPDATE y DELETE ordinarios.

## Reglas que corresponden al servicio de la API

La selección de la tasa vigente, su comparación con la tasa del crédito, la capacidad de endeudamiento, la ausencia de otros créditos en mora, el orden de imputación y la reconstrucción de saldo_capital se implementarán en la capa de negocio. Las tablas guardan los datos y las restricciones de integridad descritas arriba; este esquema no ejecuta esas decisiones automáticamente.

Las protecciones se aplican al DML ordinario. El propietario de la base puede cambiar el esquema o ejecutar TRUNCATE; la aplicación de producción utilizará permisos restringidos.

Referencia del diseño: [modelo_datos.md](modelo_datos.md).
