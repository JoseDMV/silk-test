-- Esquema inicial. Ejecutar dentro de una transacción o mediante Alembic.
CREATE EXTENSION IF NOT EXISTS btree_gist;

CREATE DOMAIN importe_cop AS NUMERIC(18,2)
    CHECK (VALUE >= 0 AND VALUE < 'Infinity'::NUMERIC);
CREATE DOMAIN tasa_decimal AS NUMERIC(18,12)
    CHECK (VALUE >= 0 AND VALUE < 'Infinity'::NUMERIC);

CREATE TYPE tipo_documento AS ENUM ('CC', 'CE', 'NIT', 'PASAPORTE');
CREATE TYPE categoria_riesgo AS ENUM ('A', 'B', 'C', 'D', 'E');
CREATE TYPE tipo_tasa AS ENUM ('EA', 'NMV');
CREATE TYPE modalidad_pago AS ENUM ('cuota_fija', 'abono_constante_capital');
CREATE TYPE estado_credito AS ENUM (
    'radicado', 'aprobado', 'desembolsado', 'al_dia',
    'en_mora', 'reestructurado', 'castigado', 'pagado'
);
CREATE TYPE medio_pago AS ENUM (
    'PSE', 'CONSIGNACION', 'DEBITO_AUTOMATICO', 'CORRESPONSAL_BANCARIO'
);
CREATE TYPE concepto_cargo AS ENUM (
    'costas_judiciales', 'seguro', 'interes_mora', 'interes_corriente', 'capital'
);
CREATE TYPE naturaleza_contable AS ENUM ('debito', 'credito');
CREATE TYPE tipo_cuenta AS ENUM (
    'activo', 'pasivo', 'patrimonio', 'ingreso', 'gasto', 'costo', 'orden'
);
CREATE TYPE tipo_evento_contable AS ENUM (
    'desembolso', 'causacion', 'recaudo', 'provision', 'ajuste', 'reversion'
);
CREATE TYPE estado_asiento AS ENUM ('borrador', 'confirmado');

CREATE TABLE clientes (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tipo_documento tipo_documento NOT NULL,
    numero_documento VARCHAR(30) NOT NULL CHECK (btrim(numero_documento) <> ''),
    nombre VARCHAR(150) NOT NULL CHECK (btrim(nombre) <> ''),
    apellidos VARCHAR(150),
    correo VARCHAR(254),
    telefono VARCHAR(30),
    ciudad VARCHAR(100) NOT NULL CHECK (btrim(ciudad) <> ''),
    scoring SMALLINT NOT NULL CHECK (scoring BETWEEN 0 AND 1000),
    categoria_riesgo categoria_riesgo NOT NULL,
    ingresos_mensuales importe_cop NOT NULL,
    gastos_mensuales importe_cop NOT NULL DEFAULT 0,
    otras_cuotas_mensuales importe_cop NOT NULL DEFAULT 0,
    creado_en TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    actualizado_en TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT cliente_documento_unico UNIQUE (tipo_documento, numero_documento),
    CONSTRAINT cliente_contacto CHECK (
        nullif(btrim(correo), '') IS NOT NULL OR nullif(btrim(telefono), '') IS NOT NULL
    )
);

CREATE TABLE tasas_usura (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    modalidad_credito VARCHAR(80) NOT NULL CHECK (btrim(modalidad_credito) <> ''),
    vigente_desde DATE NOT NULL,
    vigente_hasta DATE NOT NULL,
    tasa_efectiva_anual tasa_decimal NOT NULL,
    fuente TEXT NOT NULL CHECK (btrim(fuente) <> ''),
    referencia_certificacion VARCHAR(150) NOT NULL,
    creado_en TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT tasa_fechas_validas CHECK (vigente_hasta >= vigente_desde),
    CONSTRAINT tasa_vigencia_sin_solapamiento EXCLUDE USING gist (
        modalidad_credito WITH =,
        daterange(vigente_desde, vigente_hasta, '[]') WITH &&
    )
);

CREATE TABLE creditos (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    cliente_id UUID NOT NULL REFERENCES clientes(id) ON DELETE RESTRICT,
    tasa_usura_id UUID REFERENCES tasas_usura(id) ON DELETE RESTRICT,
    monto_solicitado importe_cop NOT NULL CHECK (monto_solicitado > 0),
    monto_aprobado importe_cop CHECK (monto_aprobado > 0),
    tasa_original tasa_decimal NOT NULL,
    tipo_tasa tipo_tasa NOT NULL,
    tasa_efectiva_anual tasa_decimal GENERATED ALWAYS AS (
        CASE WHEN tipo_tasa = 'EA' THEN tasa_original
             ELSE power(1 + tasa_original / 12, 12) - 1 END
    ) STORED,
    plazo_meses SMALLINT NOT NULL CHECK (plazo_meses > 0),
    modalidad_pago modalidad_pago NOT NULL,
    estado estado_credito NOT NULL DEFAULT 'radicado',
    fecha_solicitud DATE NOT NULL DEFAULT (CURRENT_TIMESTAMP AT TIME ZONE 'America/Bogota')::DATE,
    fecha_aprobacion DATE,
    fecha_desembolso DATE,
    saldo_capital importe_cop NOT NULL DEFAULT 0,
    scoring_evaluado SMALLINT CHECK (scoring_evaluado BETWEEN 0 AND 1000),
    riesgo_evaluado categoria_riesgo,
    ingresos_evaluados importe_cop,
    gastos_evaluados importe_cop,
    otras_cuotas_evaluadas importe_cop,
    limite_endeudamiento tasa_decimal CHECK (limite_endeudamiento > 0 AND limite_endeudamiento <= 1),
    creado_en TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    actualizado_en TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT credito_monto_aprobado CHECK (monto_aprobado <= monto_solicitado),
    CONSTRAINT credito_saldo_capital CHECK (saldo_capital <= coalesce(monto_aprobado, 0)),
    CONSTRAINT credito_fechas CHECK (
        (fecha_aprobacion IS NULL OR fecha_aprobacion >= fecha_solicitud)
        AND (fecha_desembolso IS NULL OR
             (fecha_aprobacion IS NOT NULL AND fecha_desembolso >= fecha_aprobacion))
    ),
    CONSTRAINT credito_evaluacion_requerida CHECK (
        estado = 'radicado' OR (
            monto_aprobado IS NOT NULL AND tasa_usura_id IS NOT NULL
            AND fecha_aprobacion IS NOT NULL AND scoring_evaluado > 600
            AND scoring_evaluado IS NOT NULL AND riesgo_evaluado IS NOT NULL
            AND ingresos_evaluados IS NOT NULL AND gastos_evaluados IS NOT NULL
            AND otras_cuotas_evaluadas IS NOT NULL AND limite_endeudamiento IS NOT NULL
        )
    ),
    CONSTRAINT credito_desembolso_requerido CHECK (
        estado IN ('radicado', 'aprobado') OR fecha_desembolso IS NOT NULL
    ),
    CONSTRAINT credito_saldo_sin_desembolso CHECK (fecha_desembolso IS NOT NULL OR saldo_capital = 0)
);

CREATE TABLE cuotas (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    credito_id UUID NOT NULL REFERENCES creditos(id) ON DELETE RESTRICT,
    numero SMALLINT NOT NULL CHECK (numero > 0),
    fecha_vencimiento DATE NOT NULL,
    abono_capital importe_cop NOT NULL CHECK (abono_capital > 0),
    interes_corriente importe_cop NOT NULL DEFAULT 0,
    seguro_vida importe_cop NOT NULL DEFAULT 0,
    otros_conceptos importe_cop NOT NULL DEFAULT 0,
    valor_total importe_cop GENERATED ALWAYS AS (
        abono_capital + interes_corriente + seguro_vida + otros_conceptos
    ) STORED,
    saldo_capital_proyectado importe_cop NOT NULL,
    CONSTRAINT cuota_numero_unico UNIQUE (credito_id, numero),
    CONSTRAINT cuota_identidad_credito UNIQUE (id, credito_id)
);

CREATE TABLE cuentas_contables (
    codigo VARCHAR(20) PRIMARY KEY CHECK (btrim(codigo) <> ''),
    nombre VARCHAR(150) NOT NULL CHECK (btrim(nombre) <> ''),
    naturaleza naturaleza_contable NOT NULL,
    tipo_cuenta tipo_cuenta NOT NULL,
    permite_movimiento BOOLEAN NOT NULL DEFAULT TRUE
);

CREATE TABLE asientos_contables (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    credito_id UUID NOT NULL REFERENCES creditos(id) ON DELETE RESTRICT,
    tipo_evento tipo_evento_contable NOT NULL,
    referencia_origen VARCHAR(200) NOT NULL CHECK (btrim(referencia_origen) <> ''),
    fecha_contable DATE NOT NULL,
    descripcion TEXT NOT NULL,
    estado estado_asiento NOT NULL DEFAULT 'borrador',
    asiento_revertido_id UUID,
    creado_en TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT asiento_origen_unico UNIQUE (credito_id, tipo_evento, referencia_origen),
    CONSTRAINT asiento_identidad_credito UNIQUE (id, credito_id),
    CONSTRAINT asiento_reversion_unica UNIQUE (asiento_revertido_id),
    CONSTRAINT asiento_reversion_mismo_credito FOREIGN KEY (asiento_revertido_id, credito_id)
        REFERENCES asientos_contables(id, credito_id) ON DELETE RESTRICT,
    CONSTRAINT asiento_reversion_valida CHECK (
        (tipo_evento = 'reversion') = (asiento_revertido_id IS NOT NULL)
        AND (asiento_revertido_id IS NULL OR asiento_revertido_id <> id)
    )
);

CREATE TABLE movimientos_contables (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    asiento_id UUID NOT NULL REFERENCES asientos_contables(id) ON DELETE RESTRICT,
    codigo_cuenta VARCHAR(20) NOT NULL REFERENCES cuentas_contables(codigo) ON DELETE RESTRICT,
    debito importe_cop NOT NULL DEFAULT 0,
    credito importe_cop NOT NULL DEFAULT 0,
    descripcion TEXT NOT NULL DEFAULT '',
    CONSTRAINT movimiento_un_solo_lado CHECK (
        (debito > 0 AND credito = 0) OR (credito > 0 AND debito = 0)
    )
);

CREATE TABLE cargos (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    credito_id UUID NOT NULL REFERENCES creditos(id) ON DELETE RESTRICT,
    cuota_id UUID,
    asiento_id UUID NOT NULL,
    concepto concepto_cargo NOT NULL,
    referencia_origen VARCHAR(200) NOT NULL CHECK (btrim(referencia_origen) <> ''),
    fecha_causacion DATE NOT NULL,
    fecha_exigibilidad DATE NOT NULL,
    importe importe_cop NOT NULL CHECK (importe > 0),
    creado_en TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT cargo_origen_unico UNIQUE (credito_id, referencia_origen),
    CONSTRAINT cargo_identidad_credito UNIQUE (id, credito_id),
    CONSTRAINT cargo_cuota_mismo_credito FOREIGN KEY (cuota_id, credito_id)
        REFERENCES cuotas(id, credito_id) ON DELETE RESTRICT,
    CONSTRAINT cargo_asiento_mismo_credito FOREIGN KEY (asiento_id, credito_id)
        REFERENCES asientos_contables(id, credito_id) ON DELETE RESTRICT,
    CONSTRAINT cargo_cuota_requerida CHECK (concepto = 'costas_judiciales' OR cuota_id IS NOT NULL)
);

CREATE TABLE pagos (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    credito_id UUID NOT NULL REFERENCES creditos(id) ON DELETE RESTRICT,
    asiento_id UUID NOT NULL UNIQUE,
    fecha_pago DATE NOT NULL,
    monto importe_cop NOT NULL CHECK (monto > 0),
    medio_pago medio_pago NOT NULL,
    referencia_pago VARCHAR(150) NOT NULL CHECK (btrim(referencia_pago) <> ''),
    huella_solicitud VARCHAR(64) NOT NULL CHECK (huella_solicitud ~ '^[a-f0-9]{64}$'),
    registrado_en TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT pago_referencia_unica UNIQUE (medio_pago, referencia_pago),
    CONSTRAINT pago_identidad_credito UNIQUE (id, credito_id),
    CONSTRAINT pago_asiento_mismo_credito FOREIGN KEY (asiento_id, credito_id)
        REFERENCES asientos_contables(id, credito_id) ON DELETE RESTRICT
);

CREATE TABLE aplicaciones_pago (
    pago_id UUID NOT NULL,
    cargo_id UUID NOT NULL,
    credito_id UUID NOT NULL REFERENCES creditos(id) ON DELETE RESTRICT,
    importe_aplicado importe_cop NOT NULL CHECK (importe_aplicado > 0),
    PRIMARY KEY (pago_id, cargo_id),
    CONSTRAINT aplicacion_pago_mismo_credito FOREIGN KEY (pago_id, credito_id)
        REFERENCES pagos(id, credito_id) ON DELETE RESTRICT,
    CONSTRAINT aplicacion_cargo_mismo_credito FOREIGN KEY (cargo_id, credito_id)
        REFERENCES cargos(id, credito_id) ON DELETE RESTRICT
);

CREATE TABLE provisiones_cartera (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    credito_id UUID NOT NULL REFERENCES creditos(id) ON DELETE RESTRICT,
    asiento_id UUID,
    fecha_evaluacion DATE NOT NULL,
    categoria_riesgo categoria_riesgo NOT NULL,
    base_expuesta importe_cop NOT NULL,
    metodo VARCHAR(100) NOT NULL CHECK (btrim(metodo) <> ''),
    version_metodo VARCHAR(40) NOT NULL,
    fuente TEXT NOT NULL,
    parametros_calculo JSONB NOT NULL DEFAULT '{}'::JSONB,
    monto_provision importe_cop NOT NULL,
    creado_en TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT provision_monto_valido CHECK (monto_provision <= base_expuesta),
    CONSTRAINT provision_parametros_objeto CHECK (jsonb_typeof(parametros_calculo) = 'object'),
    CONSTRAINT provision_evaluacion_unica UNIQUE (credito_id, fecha_evaluacion, metodo, version_metodo),
    CONSTRAINT provision_asiento_mismo_credito FOREIGN KEY (asiento_id, credito_id)
        REFERENCES asientos_contables(id, credito_id) ON DELETE RESTRICT
);

CREATE TABLE eventos_auditoria (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    credito_id UUID REFERENCES creditos(id) ON DELETE RESTRICT,
    entidad VARCHAR(80) NOT NULL CHECK (btrim(entidad) <> ''),
    identificador_entidad TEXT NOT NULL,
    accion VARCHAR(80) NOT NULL,
    actor VARCHAR(150) NOT NULL,
    motivo TEXT NOT NULL,
    valores_anteriores JSONB,
    valores_nuevos JSONB,
    registrado_en TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT auditoria_valores_objeto CHECK (
        (valores_anteriores IS NULL OR jsonb_typeof(valores_anteriores) = 'object')
        AND (valores_nuevos IS NULL OR jsonb_typeof(valores_nuevos) = 'object')
    )
);

CREATE INDEX idx_creditos_cliente_estado ON creditos(cliente_id, estado);
CREATE INDEX idx_creditos_tasa_usura ON creditos(tasa_usura_id);
CREATE INDEX idx_cuotas_vencimiento ON cuotas(credito_id, fecha_vencimiento);
CREATE INDEX idx_cargos_imputacion ON cargos(credito_id, concepto, fecha_exigibilidad, id);
CREATE INDEX idx_cargos_causacion ON cargos(credito_id, fecha_causacion);
CREATE INDEX idx_cargos_cuota ON cargos(cuota_id, credito_id);
CREATE INDEX idx_cargos_asiento ON cargos(asiento_id, credito_id);
CREATE INDEX idx_pagos_credito_fecha ON pagos(credito_id, fecha_pago);
CREATE INDEX idx_aplicaciones_cargo ON aplicaciones_pago(cargo_id, credito_id);
CREATE INDEX idx_aplicaciones_credito ON aplicaciones_pago(credito_id);
CREATE INDEX idx_movimientos_asiento ON movimientos_contables(asiento_id);
CREATE INDEX idx_movimientos_cuenta ON movimientos_contables(codigo_cuenta);
CREATE INDEX idx_asientos_fecha ON asientos_contables(credito_id, fecha_contable);
CREATE INDEX idx_provisiones_asiento ON provisiones_cartera(asiento_id, credito_id);
CREATE INDEX idx_auditoria_credito_fecha ON eventos_auditoria(credito_id, registrado_en);
CREATE INDEX idx_auditoria_entidad ON eventos_auditoria(entidad, identificador_entidad);

-- El crédito es el punto común de bloqueo de las escrituras financieras.
CREATE FUNCTION bloquear_credito_operacion() RETURNS TRIGGER LANGUAGE plpgsql AS $$
DECLARE anterior UUID; nuevo UUID; identificador UUID;
BEGIN
    IF TG_OP <> 'INSERT' THEN anterior := OLD.credito_id; END IF;
    IF TG_OP <> 'DELETE' THEN nuevo := NEW.credito_id; END IF;
    FOR identificador IN SELECT DISTINCT valor FROM unnest(ARRAY[anterior, nuevo]) AS lista(valor)
        WHERE valor IS NOT NULL ORDER BY valor
    LOOP
        PERFORM 1 FROM creditos WHERE id = identificador FOR UPDATE;
    END LOOP;
    IF TG_OP = 'DELETE' THEN RETURN OLD; END IF;
    RETURN NEW;
END;
$$;

CREATE FUNCTION actualizar_marca_tiempo() RETURNS TRIGGER LANGUAGE plpgsql AS $$
BEGIN
    NEW.actualizado_en := CURRENT_TIMESTAMP;
    RETURN NEW;
END;
$$;

CREATE FUNCTION proteger_asiento_confirmado() RETURNS TRIGGER LANGUAGE plpgsql AS $$
BEGIN
    IF OLD.estado = 'confirmado' THEN
        RAISE EXCEPTION 'El asiento confirmado no se modifica; registrar una reversión'
            USING ERRCODE = '55000';
    END IF;
    IF TG_OP = 'DELETE' THEN RETURN OLD; END IF;
    RETURN NEW;
END;
$$;

CREATE FUNCTION proteger_movimiento_contable() RETURNS TRIGGER LANGUAGE plpgsql AS $$
DECLARE anterior UUID; nuevo UUID; registro RECORD; estado_actual estado_asiento;
BEGIN
    IF TG_OP <> 'INSERT' THEN anterior := OLD.asiento_id; END IF;
    IF TG_OP <> 'DELETE' THEN nuevo := NEW.asiento_id; END IF;
    FOR registro IN SELECT id, credito_id FROM asientos_contables
        WHERE id = anterior OR id = nuevo ORDER BY credito_id, id
    LOOP
        PERFORM 1 FROM creditos WHERE id = registro.credito_id FOR UPDATE;
        SELECT estado INTO estado_actual FROM asientos_contables WHERE id = registro.id FOR UPDATE;
        IF estado_actual = 'confirmado' THEN
            RAISE EXCEPTION 'Los movimientos de un asiento confirmado no se modifican'
                USING ERRCODE = '55000';
        END IF;
    END LOOP;
    IF TG_OP <> 'DELETE' AND EXISTS (
        SELECT 1 FROM cuentas_contables WHERE codigo = NEW.codigo_cuenta AND NOT permite_movimiento
    ) THEN
        RAISE EXCEPTION 'La cuenta no permite movimientos' USING ERRCODE = '23514';
    END IF;
    IF TG_OP = 'DELETE' THEN RETURN OLD; END IF;
    RETURN NEW;
END;
$$;

CREATE FUNCTION verificar_asiento(identificador UUID) RETURNS VOID LANGUAGE plpgsql AS $$
DECLARE estado_actual estado_asiento; lineas BIGINT; debe NUMERIC; haber NUMERIC;
BEGIN
    SELECT estado INTO estado_actual FROM asientos_contables WHERE id = identificador;
    IF NOT FOUND THEN RETURN; END IF;
    SELECT count(*), coalesce(sum(debito), 0), coalesce(sum(credito), 0)
        INTO lineas, debe, haber FROM movimientos_contables WHERE asiento_id = identificador;
    IF estado_actual <> 'confirmado' OR lineas < 2 OR debe <> haber THEN
        RAISE EXCEPTION 'El asiento % debe estar confirmado, tener dos líneas y cuadrar', identificador
            USING ERRCODE = '23514', CONSTRAINT = 'asiento_confirmado_y_cuadrado';
    END IF;
END;
$$;

CREATE FUNCTION comprobar_cabecera_asiento() RETURNS TRIGGER LANGUAGE plpgsql AS $$
BEGIN
    PERFORM verificar_asiento(NEW.id);
    RETURN NULL;
END;
$$;

CREATE FUNCTION comprobar_movimientos_asiento() RETURNS TRIGGER LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP <> 'INSERT' THEN PERFORM verificar_asiento(OLD.asiento_id); END IF;
    IF TG_OP <> 'DELETE' THEN PERFORM verificar_asiento(NEW.asiento_id); END IF;
    RETURN NULL;
END;
$$;

CREATE FUNCTION verificar_pago(identificador UUID) RETURNS VOID LANGUAGE plpgsql AS $$
DECLARE valor NUMERIC; aplicado NUMERIC; evento tipo_evento_contable;
BEGIN
    SELECT p.monto, a.tipo_evento INTO valor, evento FROM pagos p
        JOIN asientos_contables a ON a.id = p.asiento_id WHERE p.id = identificador;
    IF NOT FOUND THEN RETURN; END IF;
    SELECT coalesce(sum(importe_aplicado), 0) INTO aplicado FROM aplicaciones_pago WHERE pago_id = identificador;
    IF aplicado <> valor OR evento NOT IN ('recaudo', 'ajuste') THEN
        RAISE EXCEPTION 'El pago % debe aplicarse completo y tener un asiento de recaudo', identificador
            USING ERRCODE = '23514', CONSTRAINT = 'pago_aplicacion_completa';
    END IF;
END;
$$;

CREATE FUNCTION verificar_cargo(identificador UUID) RETURNS VOID LANGUAGE plpgsql AS $$
DECLARE valor NUMERIC; aplicado NUMERIC;
BEGIN
    SELECT importe INTO valor FROM cargos WHERE id = identificador;
    IF NOT FOUND THEN RETURN; END IF;
    SELECT coalesce(sum(importe_aplicado), 0) INTO aplicado FROM aplicaciones_pago WHERE cargo_id = identificador;
    IF aplicado > valor THEN
        RAISE EXCEPTION 'Las aplicaciones exceden el cargo %', identificador
            USING ERRCODE = '23514', CONSTRAINT = 'cargo_sin_sobrepago';
    END IF;
END;
$$;

CREATE FUNCTION comprobar_pago() RETURNS TRIGGER LANGUAGE plpgsql AS $$
BEGIN
    PERFORM verificar_pago(NEW.id);
    RETURN NULL;
END;
$$;

CREATE FUNCTION comprobar_cargo() RETURNS TRIGGER LANGUAGE plpgsql AS $$
BEGIN
    PERFORM verificar_cargo(NEW.id);
    RETURN NULL;
END;
$$;

CREATE FUNCTION comprobar_aplicaciones() RETURNS TRIGGER LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP <> 'INSERT' THEN
        PERFORM verificar_pago(OLD.pago_id);
        PERFORM verificar_cargo(OLD.cargo_id);
    END IF;
    IF TG_OP <> 'DELETE' THEN
        PERFORM verificar_pago(NEW.pago_id);
        PERFORM verificar_cargo(NEW.cargo_id);
    END IF;
    RETURN NULL;
END;
$$;

CREATE FUNCTION proteger_auditoria() RETURNS TRIGGER LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'La auditoría se conserva; registrar un nuevo evento' USING ERRCODE = '55000';
END;
$$;

CREATE TRIGGER cliente_marca_tiempo BEFORE UPDATE ON clientes
    FOR EACH ROW EXECUTE FUNCTION actualizar_marca_tiempo();
CREATE TRIGGER credito_marca_tiempo BEFORE UPDATE ON creditos
    FOR EACH ROW EXECUTE FUNCTION actualizar_marca_tiempo();
CREATE TRIGGER a_bloquear_asiento BEFORE INSERT OR UPDATE OR DELETE ON asientos_contables
    FOR EACH ROW EXECUTE FUNCTION bloquear_credito_operacion();
CREATE TRIGGER b_proteger_asiento BEFORE UPDATE OR DELETE ON asientos_contables
    FOR EACH ROW EXECUTE FUNCTION proteger_asiento_confirmado();
CREATE TRIGGER proteger_movimiento BEFORE INSERT OR UPDATE OR DELETE ON movimientos_contables
    FOR EACH ROW EXECUTE FUNCTION proteger_movimiento_contable();
CREATE CONSTRAINT TRIGGER asiento_cuadrado AFTER INSERT OR UPDATE ON asientos_contables
    DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION comprobar_cabecera_asiento();
CREATE CONSTRAINT TRIGGER movimientos_cuadrados AFTER INSERT OR UPDATE OR DELETE ON movimientos_contables
    DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION comprobar_movimientos_asiento();
CREATE TRIGGER a_bloquear_pago BEFORE INSERT OR UPDATE OR DELETE ON pagos
    FOR EACH ROW EXECUTE FUNCTION bloquear_credito_operacion();
CREATE TRIGGER a_bloquear_cargo BEFORE INSERT OR UPDATE OR DELETE ON cargos
    FOR EACH ROW EXECUTE FUNCTION bloquear_credito_operacion();
CREATE TRIGGER a_bloquear_aplicacion BEFORE INSERT OR UPDATE OR DELETE ON aplicaciones_pago
    FOR EACH ROW EXECUTE FUNCTION bloquear_credito_operacion();
CREATE CONSTRAINT TRIGGER pago_aplicado AFTER INSERT OR UPDATE ON pagos
    DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION comprobar_pago();
CREATE CONSTRAINT TRIGGER cargo_no_excedido AFTER INSERT OR UPDATE ON cargos
    DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION comprobar_cargo();
CREATE CONSTRAINT TRIGGER aplicaciones_validas AFTER INSERT OR UPDATE OR DELETE ON aplicaciones_pago
    DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION comprobar_aplicaciones();
CREATE TRIGGER auditoria_inmutable BEFORE UPDATE OR DELETE ON eventos_auditoria
    FOR EACH ROW EXECUTE FUNCTION proteger_auditoria();


-- Descripciones utilizadas también por el diccionario de datos.
COMMENT ON TABLE clientes IS 'Identidad, contacto e información económica actual del cliente.';
COMMENT ON COLUMN clientes.id IS 'Identificador UUID generado por PostgreSQL cuando no se proporciona.';
COMMENT ON COLUMN clientes.tipo_documento IS 'Tipo de documento: CC, CE, NIT o PASAPORTE.';
COMMENT ON COLUMN clientes.numero_documento IS 'Documento como texto; conserva ceros iniciales y no se repite con su tipo.';
COMMENT ON COLUMN clientes.nombre IS 'Nombre de la persona o razón social.';
COMMENT ON COLUMN clientes.apellidos IS 'Apellidos; opcionales para una razón social.';
COMMENT ON COLUMN clientes.correo IS 'Correo de contacto. Se exige al menos correo o teléfono no vacío.';
COMMENT ON COLUMN clientes.telefono IS 'Teléfono como texto, para conservar prefijos y formato.';
COMMENT ON COLUMN clientes.ciudad IS 'Ciudad de residencia o domicilio.';
COMMENT ON COLUMN clientes.scoring IS 'Puntaje actual; la demo adopta una escala de 0 a 1000.';
COMMENT ON COLUMN clientes.categoria_riesgo IS 'Categoría A–E declarada para esta evaluación; el método se documenta por separado.';
COMMENT ON COLUMN clientes.ingresos_mensuales IS 'Ingresos mensuales declarados, en COP.';
COMMENT ON COLUMN clientes.gastos_mensuales IS 'Gastos mensuales declarados, en COP.';
COMMENT ON COLUMN clientes.otras_cuotas_mensuales IS 'Obligaciones mensuales externas declaradas, en COP.';
COMMENT ON COLUMN clientes.creado_en IS 'Instante de creación con zona horaria.';
COMMENT ON COLUMN clientes.actualizado_en IS 'Instante de la última actualización; se actualiza mediante trigger.';
COMMENT ON TABLE tasas_usura IS 'Límites efectivos anuales por modalidad y vigencia; conserva su fuente.';
COMMENT ON COLUMN tasas_usura.id IS 'Identificador UUID generado por PostgreSQL cuando no se proporciona.';
COMMENT ON COLUMN tasas_usura.modalidad_credito IS 'Modalidad a la que corresponde el límite certificado.';
COMMENT ON COLUMN tasas_usura.vigente_desde IS 'Primer día incluido en la vigencia.';
COMMENT ON COLUMN tasas_usura.vigente_hasta IS 'Último día incluido en la vigencia.';
COMMENT ON COLUMN tasas_usura.tasa_efectiva_anual IS 'Tasa efectiva anual expresada como fracción, no como porcentaje entero.';
COMMENT ON COLUMN tasas_usura.fuente IS 'URL o referencia documental que respalda el dato o método.';
COMMENT ON COLUMN tasas_usura.referencia_certificacion IS 'Identificación de la certificación usada para el límite.';
COMMENT ON COLUMN tasas_usura.creado_en IS 'Instante de creación con zona horaria.';
COMMENT ON TABLE creditos IS 'Condiciones del préstamo y evaluación histórica del otorgamiento.';
COMMENT ON COLUMN creditos.id IS 'Identificador UUID generado por PostgreSQL cuando no se proporciona.';
COMMENT ON COLUMN creditos.cliente_id IS 'Cliente titular del crédito.';
COMMENT ON COLUMN creditos.tasa_usura_id IS 'Certificación seleccionada al evaluar el crédito; su vigencia se valida en el servicio.';
COMMENT ON COLUMN creditos.monto_solicitado IS 'Importe solicitado en COP; debe ser mayor que cero.';
COMMENT ON COLUMN creditos.monto_aprobado IS 'Importe aprobado en COP; no supera lo solicitado en esta demo.';
COMMENT ON COLUMN creditos.tasa_original IS 'Tasa ingresada como fracción, interpretada según tipo_tasa.';
COMMENT ON COLUMN creditos.tipo_tasa IS 'EA para efectiva anual o NMV para nominal anual mes vencido.';
COMMENT ON COLUMN creditos.tasa_efectiva_anual IS 'Tasa efectiva anual expresada como fracción, no como porcentaje entero. PostgreSQL la genera desde la tasa original.';
COMMENT ON COLUMN creditos.plazo_meses IS 'Número positivo de cuotas mensuales.';
COMMENT ON COLUMN creditos.modalidad_pago IS 'Cuota fija o abono constante a capital.';
COMMENT ON COLUMN creditos.estado IS 'Estado del registro según su enumeración.';
COMMENT ON COLUMN creditos.fecha_solicitud IS 'Fecha de negocio de la solicitud; por defecto usa America/Bogota.';
COMMENT ON COLUMN creditos.fecha_aprobacion IS 'Fecha de aprobación; requerida fuera del estado radicado.';
COMMENT ON COLUMN creditos.fecha_desembolso IS 'Fecha del desembolso; requerida en estados activos o cerrados.';
COMMENT ON COLUMN creditos.saldo_capital IS 'Saldo materializado en COP; el servicio lo actualiza y la conciliación lo reconstruye.';
COMMENT ON COLUMN creditos.scoring_evaluado IS 'Puntaje conservado al otorgar el crédito; debe superar 600 fuera de radicado.';
COMMENT ON COLUMN creditos.riesgo_evaluado IS 'Clasificación de riesgo conservada al otorgar el crédito.';
COMMENT ON COLUMN creditos.ingresos_evaluados IS 'Ingresos en COP usados en la decisión original.';
COMMENT ON COLUMN creditos.gastos_evaluados IS 'Gastos en COP usados en la decisión original.';
COMMENT ON COLUMN creditos.otras_cuotas_evaluadas IS 'Cuotas externas en COP usadas en la decisión original.';
COMMENT ON COLUMN creditos.limite_endeudamiento IS 'Fracción máxima de endeudamiento de la política de demo, mayor que cero y hasta uno.';
COMMENT ON COLUMN creditos.creado_en IS 'Instante de creación con zona horaria.';
COMMENT ON COLUMN creditos.actualizado_en IS 'Instante de la última actualización; se actualiza mediante trigger.';
COMMENT ON TABLE cuotas IS 'Plan original de amortización; sus valores no son deuda causada automáticamente.';
COMMENT ON COLUMN cuotas.id IS 'Identificador UUID generado por PostgreSQL cuando no se proporciona.';
COMMENT ON COLUMN cuotas.credito_id IS 'Crédito al que pertenece el registro.';
COMMENT ON COLUMN cuotas.numero IS 'Número positivo de cuota, único dentro del crédito.';
COMMENT ON COLUMN cuotas.fecha_vencimiento IS 'Fecha de vencimiento de la cuota.';
COMMENT ON COLUMN cuotas.abono_capital IS 'Capital programado de la cuota en COP.';
COMMENT ON COLUMN cuotas.interes_corriente IS 'Interés programado de la cuota en COP; no implica causación anticipada.';
COMMENT ON COLUMN cuotas.seguro_vida IS 'Seguro de vida deudor programado en COP.';
COMMENT ON COLUMN cuotas.otros_conceptos IS 'Importe programado de otros conceptos; el caso base utiliza cero.';
COMMENT ON COLUMN cuotas.valor_total IS 'Suma generada de capital, interés, seguro y otros conceptos.';
COMMENT ON COLUMN cuotas.saldo_capital_proyectado IS 'Saldo del plan después de esta cuota; distinto del saldo real del crédito.';
COMMENT ON TABLE cuentas_contables IS 'Catálogo de cuentas contables; los códigos se verifican antes de cargar datos.';
COMMENT ON COLUMN cuentas_contables.codigo IS 'Código de la cuenta como texto.';
COMMENT ON COLUMN cuentas_contables.nombre IS 'Nombre de la persona o razón social.';
COMMENT ON COLUMN cuentas_contables.naturaleza IS 'Naturaleza débito o crédito de la cuenta.';
COMMENT ON COLUMN cuentas_contables.tipo_cuenta IS 'Clasificación general de la cuenta contable.';
COMMENT ON COLUMN cuentas_contables.permite_movimiento IS 'Indica si la cuenta admite líneas contables.';
COMMENT ON TABLE asientos_contables IS 'Cabecera de un evento contable; solo persisten asientos confirmados y cuadrados.';
COMMENT ON COLUMN asientos_contables.id IS 'Identificador UUID generado por PostgreSQL cuando no se proporciona.';
COMMENT ON COLUMN asientos_contables.credito_id IS 'Crédito al que pertenece el registro.';
COMMENT ON COLUMN asientos_contables.tipo_evento IS 'Desembolso, causación, recaudo, provisión, ajuste o reversión.';
COMMENT ON COLUMN asientos_contables.referencia_origen IS 'Clave estable del evento, para no duplicarlo al reprocesar.';
COMMENT ON COLUMN asientos_contables.fecha_contable IS 'Fecha de negocio del asiento.';
COMMENT ON COLUMN asientos_contables.descripcion IS 'Descripción del evento o movimiento.';
COMMENT ON COLUMN asientos_contables.estado IS 'Borrador durante el armado; debe confirmarse antes del commit y después es inmutable.';
COMMENT ON COLUMN asientos_contables.asiento_revertido_id IS 'Asiento original del mismo crédito; requerido únicamente para una reversión.';
COMMENT ON COLUMN asientos_contables.creado_en IS 'Instante de creación con zona horaria.';
COMMENT ON TABLE movimientos_contables IS 'Débitos y créditos que componen un asiento.';
COMMENT ON COLUMN movimientos_contables.id IS 'Identificador UUID generado por PostgreSQL cuando no se proporciona.';
COMMENT ON COLUMN movimientos_contables.asiento_id IS 'Asiento contable que reconoce el evento; debe pertenecer al mismo crédito cuando aplica.';
COMMENT ON COLUMN movimientos_contables.codigo_cuenta IS 'Cuenta del catálogo en la que se registra la línea.';
COMMENT ON COLUMN movimientos_contables.debito IS 'Importe en el debe; positivo únicamente si el crédito de la línea es cero.';
COMMENT ON COLUMN movimientos_contables.credito IS 'Importe en el haber; positivo únicamente si el débito de la línea es cero.';
COMMENT ON COLUMN movimientos_contables.descripcion IS 'Descripción del evento o movimiento.';
COMMENT ON TABLE cargos IS 'Deuda reconocida por concepto, fecha y crédito; el saldo se deriva de sus aplicaciones.';
COMMENT ON COLUMN cargos.id IS 'Identificador UUID generado por PostgreSQL cuando no se proporciona.';
COMMENT ON COLUMN cargos.credito_id IS 'Crédito al que pertenece el registro.';
COMMENT ON COLUMN cargos.cuota_id IS 'Cuota asociada del mismo crédito; las costas generales pueden no tener cuota.';
COMMENT ON COLUMN cargos.asiento_id IS 'Asiento contable que reconoce el evento; debe pertenecer al mismo crédito cuando aplica.';
COMMENT ON COLUMN cargos.concepto IS 'Tipo de deuda reconocida; el servicio aplica el orden definido por el enunciado.';
COMMENT ON COLUMN cargos.referencia_origen IS 'Clave estable del evento, para no duplicarlo al reprocesar.';
COMMENT ON COLUMN cargos.fecha_causacion IS 'Fecha de negocio en que se reconoce el cargo; permite recuperar días omitidos.';
COMMENT ON COLUMN cargos.fecha_exigibilidad IS 'Fecha desde la que el cargo es exigible.';
COMMENT ON COLUMN cargos.importe IS 'Importe reconocido del cargo, en COP y mayor que cero.';
COMMENT ON COLUMN cargos.creado_en IS 'Instante de creación con zona horaria.';
COMMENT ON TABLE pagos IS 'Dinero recibido, con referencia de idempotencia y asiento exclusivo.';
COMMENT ON COLUMN pagos.id IS 'Identificador UUID generado por PostgreSQL cuando no se proporciona.';
COMMENT ON COLUMN pagos.credito_id IS 'Crédito al que pertenece el registro.';
COMMENT ON COLUMN pagos.asiento_id IS 'Asiento contable que reconoce el evento; debe pertenecer al mismo crédito cuando aplica.';
COMMENT ON COLUMN pagos.fecha_pago IS 'Fecha efectiva del pago en el calendario de negocio.';
COMMENT ON COLUMN pagos.monto IS 'Dinero recibido en COP; debe aplicarse completo dentro de la transacción.';
COMMENT ON COLUMN pagos.medio_pago IS 'Canal del pago; integra la clave de idempotencia junto con su referencia.';
COMMENT ON COLUMN pagos.referencia_pago IS 'Referencia del canal; no puede repetirse dentro del mismo medio.';
COMMENT ON COLUMN pagos.huella_solicitud IS 'SHA-256 hexadecimal de los datos canónicos del pago para detectar reintentos incompatibles.';
COMMENT ON COLUMN pagos.registrado_en IS 'Instante de registro con zona horaria.';
COMMENT ON TABLE aplicaciones_pago IS 'Importe de un pago aplicado a un cargo del mismo crédito.';
COMMENT ON COLUMN aplicaciones_pago.pago_id IS 'Pago de origen de la aplicación.';
COMMENT ON COLUMN aplicaciones_pago.cargo_id IS 'Cargo que recibe la aplicación.';
COMMENT ON COLUMN aplicaciones_pago.credito_id IS 'Crédito al que pertenece el registro.';
COMMENT ON COLUMN aplicaciones_pago.importe_aplicado IS 'Parte del pago destinada al cargo, en COP y mayor que cero.';
COMMENT ON TABLE provisiones_cartera IS 'Evaluaciones históricas de pérdida estimada con método, parámetros y fuente.';
COMMENT ON COLUMN provisiones_cartera.id IS 'Identificador UUID generado por PostgreSQL cuando no se proporciona.';
COMMENT ON COLUMN provisiones_cartera.credito_id IS 'Crédito al que pertenece el registro.';
COMMENT ON COLUMN provisiones_cartera.asiento_id IS 'Asiento contable que reconoce el evento; debe pertenecer al mismo crédito cuando aplica.';
COMMENT ON COLUMN provisiones_cartera.fecha_evaluacion IS 'Fecha de negocio de la evaluación de provisión.';
COMMENT ON COLUMN provisiones_cartera.categoria_riesgo IS 'Categoría A–E declarada para esta evaluación; el método se documenta por separado.';
COMMENT ON COLUMN provisiones_cartera.base_expuesta IS 'Exposición en COP utilizada para estimar la provisión.';
COMMENT ON COLUMN provisiones_cartera.metodo IS 'Nombre del método de provisión documentado para esta evaluación.';
COMMENT ON COLUMN provisiones_cartera.version_metodo IS 'Versión del método, conservada para reproducir el cálculo.';
COMMENT ON COLUMN provisiones_cartera.fuente IS 'URL o referencia documental que respalda el dato o método.';
COMMENT ON COLUMN provisiones_cartera.parametros_calculo IS 'Parámetros del cálculo como objeto JSON, sin credenciales.';
COMMENT ON COLUMN provisiones_cartera.monto_provision IS 'Pérdida estimada en COP; no supera la base expuesta.';
COMMENT ON COLUMN provisiones_cartera.creado_en IS 'Instante de creación con zona horaria.';
COMMENT ON TABLE eventos_auditoria IS 'Registro de cambios y motivos; no admite actualización ni eliminación ordinaria.';
COMMENT ON COLUMN eventos_auditoria.id IS 'Identificador UUID generado por PostgreSQL cuando no se proporciona.';
COMMENT ON COLUMN eventos_auditoria.credito_id IS 'Crédito al que pertenece el registro.';
COMMENT ON COLUMN eventos_auditoria.entidad IS 'Nombre de la entidad afectada por la operación auditada.';
COMMENT ON COLUMN eventos_auditoria.identificador_entidad IS 'Identificador de la fila afectada, conservado como texto.';
COMMENT ON COLUMN eventos_auditoria.accion IS 'Operación registrada en la auditoría.';
COMMENT ON COLUMN eventos_auditoria.actor IS 'Identidad de quien ejecutó la operación.';
COMMENT ON COLUMN eventos_auditoria.motivo IS 'Razón de la operación o corrección.';
COMMENT ON COLUMN eventos_auditoria.valores_anteriores IS 'Objeto JSON con campos pertinentes antes del cambio; puede ser nulo al crear.';
COMMENT ON COLUMN eventos_auditoria.valores_nuevos IS 'Objeto JSON con campos pertinentes después del cambio; puede ser nulo al eliminar.';
COMMENT ON COLUMN eventos_auditoria.registrado_en IS 'Instante de registro con zona horaria.';
COMMENT ON DOMAIN importe_cop IS 'Monto COP exacto de 18 dígitos y dos decimales; no negativo ni NaN.';
COMMENT ON DOMAIN tasa_decimal IS 'Tasa exacta como fracción, con doce decimales; no negativa ni NaN.';
COMMENT ON FUNCTION bloquear_credito_operacion() IS 'Serializa escrituras financieras del mismo crédito mediante bloqueo de fila.';
COMMENT ON FUNCTION verificar_asiento(UUID) IS 'Exige confirmación, al menos dos líneas y suma de débitos igual a créditos al cerrar la transacción.';
COMMENT ON FUNCTION verificar_pago(UUID) IS 'Exige la aplicación completa del dinero recibido y un asiento de recaudo o ajuste.';
COMMENT ON FUNCTION verificar_cargo(UUID) IS 'Impide que las aplicaciones acumuladas superen el cargo.';
COMMENT ON FUNCTION proteger_auditoria() IS 'Impide modificar o borrar eventos de auditoría mediante DML ordinario.';
