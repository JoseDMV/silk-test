DO $$ BEGIN IF EXISTS (SELECT 1 FROM asientos_contables WHERE asiento_sustituto_id IS NOT NULL) THEN RAISE EXCEPTION 'No se puede retirar trazabilidad de sustituciones existentes'; END IF; END; $$;


CREATE OR REPLACE FUNCTION proteger_asiento_confirmado() RETURNS TRIGGER LANGUAGE plpgsql AS $$
BEGIN
    IF OLD.estado = 'confirmado' THEN
        RAISE EXCEPTION 'El asiento confirmado no se modifica; registrar una reversión'
            USING ERRCODE = '55000';
    END IF;
    IF TG_OP = 'DELETE' THEN RETURN OLD; END IF;
    RETURN NEW;
END;
$$;

CREATE OR REPLACE FUNCTION proteger_movimiento_contable() RETURNS TRIGGER LANGUAGE plpgsql AS $$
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

CREATE OR REPLACE FUNCTION verificar_asiento(identificador UUID) RETURNS VOID LANGUAGE plpgsql AS $$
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

DROP TRIGGER b_proteger_asiento ON asientos_contables;

CREATE TRIGGER b_proteger_asiento BEFORE UPDATE OR DELETE ON asientos_contables FOR EACH ROW EXECUTE FUNCTION proteger_asiento_confirmado();

ALTER TABLE asientos_contables DROP COLUMN asiento_sustituto_id;
