ALTER TABLE asientos_contables ADD COLUMN asiento_sustituto_id UUID;
ALTER TABLE asientos_contables ADD CONSTRAINT asiento_sustituto_mismo_credito
    FOREIGN KEY (asiento_sustituto_id, credito_id)
    REFERENCES asientos_contables(id, credito_id) ON DELETE RESTRICT;
ALTER TABLE asientos_contables ADD CONSTRAINT asiento_sustituto_unico UNIQUE (asiento_sustituto_id);
ALTER TABLE asientos_contables ADD CONSTRAINT asiento_sustituto_distinto
    CHECK (asiento_sustituto_id IS NULL OR asiento_sustituto_id <> id);
COMMENT ON COLUMN asientos_contables.asiento_sustituto_id IS
    'Sustituto de un asiento heredado inválido, conservado sin editar sus líneas; el mayor utiliza el sustituto.';

CREATE OR REPLACE FUNCTION proteger_asiento_confirmado() RETURNS TRIGGER LANGUAGE plpgsql AS $$
DECLARE lineas BIGINT; debe NUMERIC; haber NUMERIC; destino RECORD;
BEGIN
    IF TG_OP = 'INSERT' THEN
        IF NEW.asiento_sustituto_id IS NOT NULL THEN
            RAISE EXCEPTION 'La sustitución solo corresponde a un registro heredado existente'
                USING ERRCODE = '55000';
        END IF;
        RETURN NEW;
    END IF;
    IF OLD.asiento_sustituto_id IS NOT NULL THEN
        RAISE EXCEPTION 'El asiento sustituido se conserva sin modificaciones' USING ERRCODE = '55000';
    END IF;
    IF TG_OP = 'UPDATE' AND NEW.asiento_sustituto_id IS NOT NULL THEN
        IF (to_jsonb(NEW) - 'asiento_sustituto_id') <> (to_jsonb(OLD) - 'asiento_sustituto_id')
            OR OLD.creado_en >= transaction_timestamp() THEN
            RAISE EXCEPTION 'Solo se admite enlazar un sustituto sin alterar el original existente'
                USING ERRCODE = '55000';
        END IF;
        SELECT count(*), coalesce(sum(debito),0), coalesce(sum(credito),0)
            INTO lineas, debe, haber FROM movimientos_contables WHERE asiento_id=OLD.id;
        IF OLD.estado='confirmado' AND lineas >= 2 AND debe=haber THEN
            RAISE EXCEPTION 'Un asiento válido se corrige con reversión, no con sustitución'
                USING ERRCODE = '55000';
        END IF;
        IF EXISTS (SELECT 1 FROM asientos_contables WHERE asiento_sustituto_id=OLD.id) THEN
            RAISE EXCEPTION 'No se permiten cadenas de sustituciones' USING ERRCODE = '55000';
        END IF;
        SELECT * INTO destino FROM asientos_contables WHERE id=NEW.asiento_sustituto_id;
        IF NOT FOUND OR destino.credito_id<>OLD.credito_id OR destino.tipo_evento<>'ajuste'
            OR destino.fecha_contable<>OLD.fecha_contable OR destino.asiento_sustituto_id IS NOT NULL THEN
            RAISE EXCEPTION 'El sustituto debe ser un ajuste del mismo crédito y fecha'
                USING ERRCODE = '23514';
        END IF;
        PERFORM verificar_asiento(destino.id);
        IF NOT EXISTS (
            SELECT 1 FROM eventos_auditoria WHERE entidad='asientos_contables'
              AND identificador_entidad=OLD.id::text AND accion='sustituir_asiento_legado'
              AND valores_nuevos->>'asiento_sustituto_id'=destino.id::text
              AND btrim(actor)<>'' AND btrim(motivo)<>''
        ) THEN
            RAISE EXCEPTION 'La sustitución requiere evidencia y responsable en auditoría'
                USING ERRCODE = '23514';
        END IF;
        RETURN NEW;
    END IF;
    IF OLD.estado = 'confirmado' THEN
        RAISE EXCEPTION 'El asiento confirmado no se modifica; registrar una reversión'
            USING ERRCODE = '55000';
    END IF;
    IF TG_OP = 'DELETE' THEN RETURN OLD; END IF;
    RETURN NEW;
END;
$$;

DROP TRIGGER b_proteger_asiento ON asientos_contables;
CREATE TRIGGER b_proteger_asiento BEFORE INSERT OR UPDATE OR DELETE ON asientos_contables
    FOR EACH ROW EXECUTE FUNCTION proteger_asiento_confirmado();

CREATE OR REPLACE FUNCTION proteger_movimiento_contable() RETURNS TRIGGER LANGUAGE plpgsql AS $$
DECLARE anterior UUID; nuevo UUID; registro RECORD; estado_actual estado_asiento; sustituido UUID;
BEGIN
    IF TG_OP <> 'INSERT' THEN anterior := OLD.asiento_id; END IF;
    IF TG_OP <> 'DELETE' THEN nuevo := NEW.asiento_id; END IF;
    FOR registro IN SELECT id, credito_id FROM asientos_contables
        WHERE id = anterior OR id = nuevo ORDER BY credito_id, id
    LOOP
        PERFORM 1 FROM creditos WHERE id = registro.credito_id FOR UPDATE;
        SELECT estado, asiento_sustituto_id INTO estado_actual, sustituido
            FROM asientos_contables WHERE id = registro.id FOR UPDATE;
        IF estado_actual = 'confirmado' OR sustituido IS NOT NULL THEN
            RAISE EXCEPTION 'Los movimientos de un asiento confirmado o sustituido no se modifican'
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

CREATE OR REPLACE FUNCTION verificar_asiento(identificador UUID) RETURNS VOID LANGUAGE plpgsql AS $$
DECLARE estado_actual estado_asiento; lineas BIGINT; debe NUMERIC; haber NUMERIC; sustituto UUID;
BEGIN
    SELECT estado, asiento_sustituto_id INTO estado_actual, sustituto
        FROM asientos_contables WHERE id = identificador;
    IF NOT FOUND THEN RETURN; END IF;
    IF sustituto IS NOT NULL THEN
        IF NOT EXISTS (
            SELECT 1 FROM eventos_auditoria WHERE entidad='asientos_contables'
              AND identificador_entidad=identificador::text AND accion='sustituir_asiento_legado'
              AND valores_nuevos->>'asiento_sustituto_id'=sustituto::text
        ) THEN
            RAISE EXCEPTION 'Falta evidencia de la sustitución' USING ERRCODE='23514';
        END IF;
        PERFORM verificar_asiento(sustituto);
        RETURN;
    END IF;
    SELECT count(*), coalesce(sum(debito), 0), coalesce(sum(credito), 0)
        INTO lineas, debe, haber FROM movimientos_contables WHERE asiento_id = identificador;
    IF estado_actual <> 'confirmado' OR lineas < 2 OR debe <> haber THEN
        RAISE EXCEPTION 'El asiento % debe estar confirmado, tener dos líneas y cuadrar', identificador
            USING ERRCODE = '23514', CONSTRAINT = 'asiento_confirmado_y_cuadrado';
    END IF;
END;
$$;
