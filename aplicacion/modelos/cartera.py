from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import TYPE_CHECKING
from uuid import UUID

from sqlalchemy import (
    CheckConstraint,
    Computed,
    Date,
    DateTime,
    FetchedValue,
    ForeignKeyConstraint,
    Index,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    text,
)
from sqlalchemy.dialects.postgresql import ExcludeConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from aplicacion.extensiones import base_datos
from aplicacion.modelos.tipos import (
    CATEGORIA_RIESGO,
    CONCEPTO_CARGO,
    ESTADO_CREDITO,
    IMPORTE_COP,
    MEDIO_PAGO,
    MODALIDAD_PAGO,
    TASA_DECIMAL,
    TIPO_DOCUMENTO,
    TIPO_TASA,
)

if TYPE_CHECKING:
    from aplicacion.modelos.auditoria import ProvisionCartera
    from aplicacion.modelos.contabilidad import AsientoContable


class Cliente(base_datos.Model):
    __tablename__ = "clientes"
    __table_args__ = (
        UniqueConstraint("tipo_documento", "numero_documento", name="cliente_documento_unico"),
        CheckConstraint(
            (
                "NULLIF(btrim(correo::text), ''::text) IS NOT NULL OR "
                "NULLIF(btrim(telefono::text), ''::text) IS NOT NULL"
            ),
            name="cliente_contacto",
        ),
        CheckConstraint("btrim(ciudad::text) <> ''::text", name="clientes_ciudad_check"),
        CheckConstraint("btrim(nombre::text) <> ''::text", name="clientes_nombre_check"),
        CheckConstraint(
            "btrim(numero_documento::text) <> ''::text", name="clientes_numero_documento_check"
        ),
        CheckConstraint("scoring >= 0 AND scoring <= 1000", name="clientes_scoring_check"),
        {"comment": "Identidad, contacto e información económica actual del cliente."},
    )

    id: Mapped[UUID] = mapped_column(
        Uuid,
        server_default=text("gen_random_uuid()"),
        primary_key=True,
        comment="Identificador UUID generado por PostgreSQL cuando no se proporciona.",
    )
    tipo_documento: Mapped[str] = mapped_column(
        TIPO_DOCUMENTO,
        comment="Tipo de documento: CC, CE, NIT o PASAPORTE.",
    )
    numero_documento: Mapped[str] = mapped_column(
        String(30),
        comment="Documento como texto; conserva ceros iniciales y no se repite con su tipo.",
    )
    nombre: Mapped[str] = mapped_column(
        String(150),
        comment="Nombre de la persona o razón social.",
    )
    apellidos: Mapped[str | None] = mapped_column(
        String(150),
        comment="Apellidos; opcionales para una razón social.",
    )
    correo: Mapped[str | None] = mapped_column(
        String(254),
        comment="Correo de contacto. Se exige al menos correo o teléfono no vacío.",
    )
    telefono: Mapped[str | None] = mapped_column(
        String(30),
        comment="Teléfono como texto, para conservar prefijos y formato.",
    )
    ciudad: Mapped[str] = mapped_column(
        String(100),
        comment="Ciudad de residencia o domicilio.",
    )
    scoring: Mapped[int] = mapped_column(
        SmallInteger,
        comment="Puntaje actual; la demo adopta una escala de 0 a 1000.",
    )
    categoria_riesgo: Mapped[str] = mapped_column(
        CATEGORIA_RIESGO,
        comment=(
            "Categoría A–E declarada para esta evaluación; el método se documenta por separado."
        ),
    )
    ingresos_mensuales: Mapped[Decimal] = mapped_column(
        IMPORTE_COP,
        comment="Ingresos mensuales declarados, en COP.",
    )
    gastos_mensuales: Mapped[Decimal] = mapped_column(
        IMPORTE_COP,
        server_default=text("0"),
        comment="Gastos mensuales declarados, en COP.",
    )
    otras_cuotas_mensuales: Mapped[Decimal] = mapped_column(
        IMPORTE_COP,
        server_default=text("0"),
        comment="Obligaciones mensuales externas declaradas, en COP.",
    )
    creado_en: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=text("CURRENT_TIMESTAMP"),
        comment="Instante de creación con zona horaria.",
    )
    actualizado_en: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=text("CURRENT_TIMESTAMP"),
        server_onupdate=FetchedValue(),
        comment="Instante de la última actualización; se actualiza mediante trigger.",
    )

    creditos: Mapped[list[Credito]] = relationship(back_populates="cliente", passive_deletes="all")


class TasaUsura(base_datos.Model):
    __tablename__ = "tasas_usura"
    __table_args__ = (
        CheckConstraint("vigente_hasta >= vigente_desde", name="tasa_fechas_validas"),
        CheckConstraint("btrim(fuente) <> ''::text", name="tasas_usura_fuente_check"),
        CheckConstraint(
            "btrim(modalidad_credito::text) <> ''::text", name="tasas_usura_modalidad_credito_check"
        ),
        ExcludeConstraint(
            ("modalidad_credito", "="),
            (text("daterange(vigente_desde, vigente_hasta, '[]')"), "&&"),
            using="gist",
            name="tasa_vigencia_sin_solapamiento",
        ),
        {"comment": "Límites efectivos anuales por modalidad y vigencia; conserva su fuente."},
    )

    id: Mapped[UUID] = mapped_column(
        Uuid,
        server_default=text("gen_random_uuid()"),
        primary_key=True,
        comment="Identificador UUID generado por PostgreSQL cuando no se proporciona.",
    )
    modalidad_credito: Mapped[str] = mapped_column(
        String(80),
        comment="Modalidad a la que corresponde el límite certificado.",
    )
    vigente_desde: Mapped[date] = mapped_column(
        Date,
        comment="Primer día incluido en la vigencia.",
    )
    vigente_hasta: Mapped[date] = mapped_column(
        Date,
        comment="Último día incluido en la vigencia.",
    )
    tasa_efectiva_anual: Mapped[Decimal] = mapped_column(
        TASA_DECIMAL,
        comment="Tasa efectiva anual expresada como fracción, no como porcentaje entero.",
    )
    fuente: Mapped[str] = mapped_column(
        Text,
        comment="URL o referencia documental que respalda el dato o método.",
    )
    referencia_certificacion: Mapped[str] = mapped_column(
        String(150),
        comment="Identificación de la certificación usada para el límite.",
    )
    creado_en: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=text("CURRENT_TIMESTAMP"),
        comment="Instante de creación con zona horaria.",
    )

    creditos: Mapped[list[Credito]] = relationship(
        back_populates="tasa_usura", passive_deletes="all"
    )


class Credito(base_datos.Model):
    __tablename__ = "creditos"
    __table_args__ = (
        ForeignKeyConstraint(
            ["cliente_id"], ["clientes.id"], name="creditos_cliente_id_fkey", ondelete="RESTRICT"
        ),
        ForeignKeyConstraint(
            ["tasa_usura_id"],
            ["tasas_usura.id"],
            name="creditos_tasa_usura_id_fkey",
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            (
                "(estado = ANY (ARRAY['radicado'::estado_credito, "
                "'aprobado'::estado_credito])) OR fecha_desembolso IS NOT NULL"
            ),
            name="credito_desembolso_requerido",
        ),
        CheckConstraint(
            (
                "estado = 'radicado'::estado_credito OR monto_aprobado IS NOT NULL AND "
                "tasa_usura_id IS NOT NULL AND fecha_aprobacion IS NOT NULL AND "
                "scoring_evaluado > 600 AND scoring_evaluado IS NOT NULL AND "
                "riesgo_evaluado IS NOT NULL AND ingresos_evaluados IS NOT NULL AND "
                "gastos_evaluados IS NOT NULL AND otras_cuotas_evaluadas IS NOT NULL AND "
                "limite_endeudamiento IS NOT NULL"
            ),
            name="credito_evaluacion_requerida",
        ),
        CheckConstraint(
            (
                "(fecha_aprobacion IS NULL OR fecha_aprobacion >= fecha_solicitud) AND "
                "(fecha_desembolso IS NULL OR fecha_aprobacion IS NOT NULL AND "
                "fecha_desembolso >= fecha_aprobacion)"
            ),
            name="credito_fechas",
        ),
        CheckConstraint(
            "monto_aprobado::numeric <= monto_solicitado::numeric", name="credito_monto_aprobado"
        ),
        CheckConstraint(
            "saldo_capital::numeric <= COALESCE(monto_aprobado::numeric, 0::numeric)",
            name="credito_saldo_capital",
        ),
        CheckConstraint(
            "fecha_desembolso IS NOT NULL OR saldo_capital::numeric = 0::numeric",
            name="credito_saldo_sin_desembolso",
        ),
        CheckConstraint(
            (
                "limite_endeudamiento::numeric > 0::numeric AND "
                "limite_endeudamiento::numeric <= 1::numeric"
            ),
            name="creditos_limite_endeudamiento_check",
        ),
        CheckConstraint(
            "monto_aprobado::numeric > 0::numeric", name="creditos_monto_aprobado_check"
        ),
        CheckConstraint(
            "monto_solicitado::numeric > 0::numeric", name="creditos_monto_solicitado_check"
        ),
        CheckConstraint("plazo_meses > 0", name="creditos_plazo_meses_check"),
        CheckConstraint(
            "scoring_evaluado >= 0 AND scoring_evaluado <= 1000",
            name="creditos_scoring_evaluado_check",
        ),
        Index("idx_creditos_cliente_estado", "cliente_id", "estado"),
        Index("idx_creditos_tasa_usura", "tasa_usura_id"),
        {"comment": "Condiciones del préstamo y evaluación histórica del otorgamiento."},
    )

    id: Mapped[UUID] = mapped_column(
        Uuid,
        server_default=text("gen_random_uuid()"),
        primary_key=True,
        comment="Identificador UUID generado por PostgreSQL cuando no se proporciona.",
    )
    cliente_id: Mapped[UUID] = mapped_column(
        Uuid,
        comment="Cliente titular del crédito.",
    )
    tasa_usura_id: Mapped[UUID | None] = mapped_column(
        Uuid,
        comment=(
            "Certificación seleccionada al evaluar el crédito; su vigencia se valida "
            "en el servicio."
        ),
    )
    monto_solicitado: Mapped[Decimal] = mapped_column(
        IMPORTE_COP,
        comment="Importe solicitado en COP; debe ser mayor que cero.",
    )
    monto_aprobado: Mapped[Decimal | None] = mapped_column(
        IMPORTE_COP,
        comment="Importe aprobado en COP; no supera lo solicitado en esta demo.",
    )
    tasa_original: Mapped[Decimal] = mapped_column(
        TASA_DECIMAL,
        comment="Tasa ingresada como fracción, interpretada según tipo_tasa.",
    )
    tipo_tasa: Mapped[str] = mapped_column(
        TIPO_TASA,
        comment="EA para efectiva anual o NMV para nominal anual mes vencido.",
    )
    tasa_efectiva_anual: Mapped[Decimal | None] = mapped_column(
        TASA_DECIMAL,
        Computed(
            (
                "\nCASE\n    WHEN (tipo_tasa = 'EA'::tipo_tasa) THEN "
                "(tasa_original)::numeric\n    ELSE (power(((1)::numeric + "
                "((tasa_original)::numeric / (12)::numeric)), (12)::numeric) - "
                "(1)::numeric)\nEND"
            ),
            persisted=True,
        ),
        comment=(
            "Tasa efectiva anual expresada como fracción, no como porcentaje entero. "
            "PostgreSQL la genera desde la tasa original."
        ),
    )
    plazo_meses: Mapped[int] = mapped_column(
        SmallInteger,
        comment="Número positivo de cuotas mensuales.",
    )
    modalidad_pago: Mapped[str] = mapped_column(
        MODALIDAD_PAGO,
        comment="Cuota fija o abono constante a capital.",
    )
    estado: Mapped[str] = mapped_column(
        ESTADO_CREDITO,
        server_default=text("'radicado'::estado_credito"),
        comment="Estado del registro según su enumeración.",
    )
    fecha_solicitud: Mapped[date] = mapped_column(
        Date,
        server_default=text("((CURRENT_TIMESTAMP AT TIME ZONE 'America/Bogota'::text))::date"),
        comment="Fecha de negocio de la solicitud; por defecto usa America/Bogota.",
    )
    fecha_aprobacion: Mapped[date | None] = mapped_column(
        Date,
        comment="Fecha de aprobación; requerida fuera del estado radicado.",
    )
    fecha_desembolso: Mapped[date | None] = mapped_column(
        Date,
        comment="Fecha del desembolso; requerida en estados activos o cerrados.",
    )
    saldo_capital: Mapped[Decimal] = mapped_column(
        IMPORTE_COP,
        server_default=text("0"),
        comment=(
            "Saldo materializado en COP; el servicio lo actualiza y la conciliación lo reconstruye."
        ),
    )
    scoring_evaluado: Mapped[int | None] = mapped_column(
        SmallInteger,
        comment=("Puntaje conservado al otorgar el crédito; debe superar 600 fuera de radicado."),
    )
    riesgo_evaluado: Mapped[str | None] = mapped_column(
        CATEGORIA_RIESGO,
        comment="Clasificación de riesgo conservada al otorgar el crédito.",
    )
    ingresos_evaluados: Mapped[Decimal | None] = mapped_column(
        IMPORTE_COP,
        comment="Ingresos en COP usados en la decisión original.",
    )
    gastos_evaluados: Mapped[Decimal | None] = mapped_column(
        IMPORTE_COP,
        comment="Gastos en COP usados en la decisión original.",
    )
    otras_cuotas_evaluadas: Mapped[Decimal | None] = mapped_column(
        IMPORTE_COP,
        comment="Cuotas externas en COP usadas en la decisión original.",
    )
    limite_endeudamiento: Mapped[Decimal | None] = mapped_column(
        TASA_DECIMAL,
        comment=(
            "Fracción máxima de endeudamiento de la política de demo, mayor que cero y hasta uno."
        ),
    )
    creado_en: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=text("CURRENT_TIMESTAMP"),
        comment="Instante de creación con zona horaria.",
    )
    actualizado_en: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=text("CURRENT_TIMESTAMP"),
        server_onupdate=FetchedValue(),
        comment="Instante de la última actualización; se actualiza mediante trigger.",
    )

    cliente: Mapped[Cliente] = relationship(back_populates="creditos")
    tasa_usura: Mapped[TasaUsura | None] = relationship(back_populates="creditos")
    cuotas: Mapped[list[Cuota]] = relationship(
        back_populates="credito", order_by="Cuota.numero", passive_deletes="all"
    )
    cargos: Mapped[list[Cargo]] = relationship(back_populates="credito", passive_deletes="all")
    pagos: Mapped[list[Pago]] = relationship(back_populates="credito", passive_deletes="all")
    asientos: Mapped[list[AsientoContable]] = relationship(
        back_populates="credito", passive_deletes="all"
    )
    provisiones: Mapped[list[ProvisionCartera]] = relationship(
        back_populates="credito", passive_deletes="all"
    )


class Cuota(base_datos.Model):
    __tablename__ = "cuotas"
    __table_args__ = (
        UniqueConstraint("id", "credito_id", name="cuota_identidad_credito"),
        UniqueConstraint("credito_id", "numero", name="cuota_numero_unico"),
        ForeignKeyConstraint(
            ["credito_id"], ["creditos.id"], name="cuotas_credito_id_fkey", ondelete="RESTRICT"
        ),
        CheckConstraint("abono_capital::numeric > 0::numeric", name="cuotas_abono_capital_check"),
        CheckConstraint("numero > 0", name="cuotas_numero_check"),
        Index("idx_cuotas_vencimiento", "credito_id", "fecha_vencimiento"),
        {
            "comment": (
                "Plan original de amortización; sus valores no son deuda causada automáticamente."
            )
        },
    )

    id: Mapped[UUID] = mapped_column(
        Uuid,
        server_default=text("gen_random_uuid()"),
        primary_key=True,
        comment="Identificador UUID generado por PostgreSQL cuando no se proporciona.",
    )
    credito_id: Mapped[UUID] = mapped_column(
        Uuid,
        comment="Crédito al que pertenece el registro.",
    )
    numero: Mapped[int] = mapped_column(
        SmallInteger,
        comment="Número positivo de cuota, único dentro del crédito.",
    )
    fecha_vencimiento: Mapped[date] = mapped_column(
        Date,
        comment="Fecha de vencimiento de la cuota.",
    )
    abono_capital: Mapped[Decimal] = mapped_column(
        IMPORTE_COP,
        comment="Capital programado de la cuota en COP.",
    )
    interes_corriente: Mapped[Decimal] = mapped_column(
        IMPORTE_COP,
        server_default=text("0"),
        comment="Interés programado de la cuota en COP; no implica causación anticipada.",
    )
    seguro_vida: Mapped[Decimal] = mapped_column(
        IMPORTE_COP,
        server_default=text("0"),
        comment="Seguro de vida deudor programado en COP.",
    )
    otros_conceptos: Mapped[Decimal] = mapped_column(
        IMPORTE_COP,
        server_default=text("0"),
        comment="Importe programado de otros conceptos; el caso base utiliza cero.",
    )
    valor_total: Mapped[Decimal | None] = mapped_column(
        IMPORTE_COP,
        Computed(
            (
                "((((abono_capital)::numeric + (interes_corriente)::numeric) + "
                "(seguro_vida)::numeric) + (otros_conceptos)::numeric)"
            ),
            persisted=True,
        ),
        comment="Suma generada de capital, interés, seguro y otros conceptos.",
    )
    saldo_capital_proyectado: Mapped[Decimal] = mapped_column(
        IMPORTE_COP,
        comment="Saldo del plan después de esta cuota; distinto del saldo real del crédito.",
    )

    credito: Mapped[Credito] = relationship(back_populates="cuotas")


class Cargo(base_datos.Model):
    __tablename__ = "cargos"
    __table_args__ = (
        UniqueConstraint("id", "credito_id", name="cargo_identidad_credito"),
        UniqueConstraint("credito_id", "referencia_origen", name="cargo_origen_unico"),
        ForeignKeyConstraint(
            ["asiento_id", "credito_id"],
            ["asientos_contables.id", "asientos_contables.credito_id"],
            name="cargo_asiento_mismo_credito",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["cuota_id", "credito_id"],
            ["cuotas.id", "cuotas.credito_id"],
            name="cargo_cuota_mismo_credito",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["credito_id"], ["creditos.id"], name="cargos_credito_id_fkey", ondelete="RESTRICT"
        ),
        CheckConstraint(
            "concepto = 'costas_judiciales'::concepto_cargo OR cuota_id IS NOT NULL",
            name="cargo_cuota_requerida",
        ),
        CheckConstraint("importe::numeric > 0::numeric", name="cargos_importe_check"),
        CheckConstraint(
            "btrim(referencia_origen::text) <> ''::text", name="cargos_referencia_origen_check"
        ),
        Index("idx_cargos_asiento", "asiento_id", "credito_id"),
        Index("idx_cargos_causacion", "credito_id", "fecha_causacion"),
        Index("idx_cargos_cuota", "cuota_id", "credito_id"),
        Index("idx_cargos_imputacion", "credito_id", "concepto", "fecha_exigibilidad", "id"),
        {
            "comment": (
                "Deuda reconocida por concepto, fecha y crédito; el saldo se deriva de "
                "sus aplicaciones."
            )
        },
    )

    id: Mapped[UUID] = mapped_column(
        Uuid,
        server_default=text("gen_random_uuid()"),
        primary_key=True,
        comment="Identificador UUID generado por PostgreSQL cuando no se proporciona.",
    )
    credito_id: Mapped[UUID] = mapped_column(
        Uuid,
        comment="Crédito al que pertenece el registro.",
    )
    cuota_id: Mapped[UUID | None] = mapped_column(
        Uuid,
        comment=("Cuota asociada del mismo crédito; las costas generales pueden no tener cuota."),
    )
    asiento_id: Mapped[UUID] = mapped_column(
        Uuid,
        comment=(
            "Asiento contable que reconoce el evento; debe pertenecer al mismo "
            "crédito cuando aplica."
        ),
    )
    concepto: Mapped[str] = mapped_column(
        CONCEPTO_CARGO,
        comment=(
            "Tipo de deuda reconocida; el servicio aplica el orden definido por el enunciado."
        ),
    )
    referencia_origen: Mapped[str] = mapped_column(
        String(200),
        comment="Clave estable del evento, para no duplicarlo al reprocesar.",
    )
    fecha_causacion: Mapped[date] = mapped_column(
        Date,
        comment=("Fecha de negocio en que se reconoce el cargo; permite recuperar días omitidos."),
    )
    fecha_exigibilidad: Mapped[date] = mapped_column(
        Date,
        comment="Fecha desde la que el cargo es exigible.",
    )
    importe: Mapped[Decimal] = mapped_column(
        IMPORTE_COP,
        comment="Importe reconocido del cargo, en COP y mayor que cero.",
    )
    creado_en: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=text("CURRENT_TIMESTAMP"),
        comment="Instante de creación con zona horaria.",
    )

    credito: Mapped[Credito] = relationship(back_populates="cargos")
    cuota: Mapped[Cuota | None] = relationship(viewonly=True)
    asiento: Mapped[AsientoContable] = relationship(viewonly=True)
    aplicaciones: Mapped[list[AplicacionPago]] = relationship(viewonly=True)


class Pago(base_datos.Model):
    __tablename__ = "pagos"
    __table_args__ = (
        UniqueConstraint("id", "credito_id", name="pago_identidad_credito"),
        UniqueConstraint("medio_pago", "referencia_pago", name="pago_referencia_unica"),
        UniqueConstraint("asiento_id", name="pagos_asiento_id_key"),
        ForeignKeyConstraint(
            ["asiento_id", "credito_id"],
            ["asientos_contables.id", "asientos_contables.credito_id"],
            name="pago_asiento_mismo_credito",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["credito_id"], ["creditos.id"], name="pagos_credito_id_fkey", ondelete="RESTRICT"
        ),
        CheckConstraint(
            "huella_solicitud::text ~ '^[a-f0-9]{64}$'::text", name="pagos_huella_solicitud_check"
        ),
        CheckConstraint("monto::numeric > 0::numeric", name="pagos_monto_check"),
        CheckConstraint(
            "btrim(referencia_pago::text) <> ''::text", name="pagos_referencia_pago_check"
        ),
        Index("idx_pagos_credito_fecha", "credito_id", "fecha_pago"),
        {"comment": "Dinero recibido, con referencia de idempotencia y asiento exclusivo."},
    )

    id: Mapped[UUID] = mapped_column(
        Uuid,
        server_default=text("gen_random_uuid()"),
        primary_key=True,
        comment="Identificador UUID generado por PostgreSQL cuando no se proporciona.",
    )
    credito_id: Mapped[UUID] = mapped_column(
        Uuid,
        comment="Crédito al que pertenece el registro.",
    )
    asiento_id: Mapped[UUID] = mapped_column(
        Uuid,
        comment=(
            "Asiento contable que reconoce el evento; debe pertenecer al mismo "
            "crédito cuando aplica."
        ),
    )
    fecha_pago: Mapped[date] = mapped_column(
        Date,
        comment="Fecha efectiva del pago en el calendario de negocio.",
    )
    monto: Mapped[Decimal] = mapped_column(
        IMPORTE_COP,
        comment="Dinero recibido en COP; debe aplicarse completo dentro de la transacción.",
    )
    medio_pago: Mapped[str] = mapped_column(
        MEDIO_PAGO,
        comment="Canal del pago; integra la clave de idempotencia junto con su referencia.",
    )
    referencia_pago: Mapped[str] = mapped_column(
        String(150),
        comment="Referencia del canal; no puede repetirse dentro del mismo medio.",
    )
    huella_solicitud: Mapped[str] = mapped_column(
        String(64),
        comment=(
            "SHA-256 hexadecimal de los datos canónicos del pago para detectar "
            "reintentos incompatibles."
        ),
    )
    registrado_en: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=text("CURRENT_TIMESTAMP"),
        comment="Instante de registro con zona horaria.",
    )

    credito: Mapped[Credito] = relationship(back_populates="pagos")
    asiento: Mapped[AsientoContable] = relationship(viewonly=True)
    aplicaciones: Mapped[list[AplicacionPago]] = relationship(viewonly=True)


class AplicacionPago(base_datos.Model):
    __tablename__ = "aplicaciones_pago"
    __table_args__ = (
        ForeignKeyConstraint(
            ["cargo_id", "credito_id"],
            ["cargos.id", "cargos.credito_id"],
            name="aplicacion_cargo_mismo_credito",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["pago_id", "credito_id"],
            ["pagos.id", "pagos.credito_id"],
            name="aplicacion_pago_mismo_credito",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["credito_id"],
            ["creditos.id"],
            name="aplicaciones_pago_credito_id_fkey",
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            "importe_aplicado::numeric > 0::numeric",
            name="aplicaciones_pago_importe_aplicado_check",
        ),
        Index("idx_aplicaciones_cargo", "cargo_id", "credito_id"),
        Index("idx_aplicaciones_credito", "credito_id"),
        {"comment": "Importe de un pago aplicado a un cargo del mismo crédito."},
    )

    pago_id: Mapped[UUID] = mapped_column(
        Uuid,
        primary_key=True,
        comment="Pago de origen de la aplicación.",
    )
    cargo_id: Mapped[UUID] = mapped_column(
        Uuid,
        primary_key=True,
        comment="Cargo que recibe la aplicación.",
    )
    credito_id: Mapped[UUID] = mapped_column(
        Uuid,
        comment="Crédito al que pertenece el registro.",
    )
    importe_aplicado: Mapped[Decimal] = mapped_column(
        IMPORTE_COP,
        comment="Parte del pago destinada al cargo, en COP y mayor que cero.",
    )

    pago: Mapped[Pago] = relationship(viewonly=True)
    cargo: Mapped[Cargo] = relationship(viewonly=True)
