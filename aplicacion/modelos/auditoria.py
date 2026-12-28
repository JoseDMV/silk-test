from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import TYPE_CHECKING
from uuid import UUID

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    ForeignKeyConstraint,
    Index,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from aplicacion.extensiones import base_datos
from aplicacion.modelos.tipos import CATEGORIA_RIESGO, IMPORTE_COP

if TYPE_CHECKING:
    from aplicacion.modelos.cartera import Credito
    from aplicacion.modelos.contabilidad import AsientoContable


class ProvisionCartera(base_datos.Model):
    __tablename__ = "provisiones_cartera"
    __table_args__ = (
        UniqueConstraint(
            "credito_id",
            "fecha_evaluacion",
            "metodo",
            "version_metodo",
            name="provision_evaluacion_unica",
        ),
        ForeignKeyConstraint(
            ["asiento_id", "credito_id"],
            ["asientos_contables.id", "asientos_contables.credito_id"],
            name="provision_asiento_mismo_credito",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["credito_id"],
            ["creditos.id"],
            name="provisiones_cartera_credito_id_fkey",
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            "monto_provision::numeric <= base_expuesta::numeric", name="provision_monto_valido"
        ),
        CheckConstraint(
            "jsonb_typeof(parametros_calculo) = 'object'::text", name="provision_parametros_objeto"
        ),
        CheckConstraint("btrim(metodo::text) <> ''::text", name="provisiones_cartera_metodo_check"),
        Index("idx_provisiones_asiento", "asiento_id", "credito_id"),
        {
            "comment": (
                "Evaluaciones históricas de pérdida estimada con método, parámetros y fuente."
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
    asiento_id: Mapped[UUID | None] = mapped_column(
        Uuid,
        comment=(
            "Asiento contable que reconoce el evento; debe pertenecer al mismo "
            "crédito cuando aplica."
        ),
    )
    fecha_evaluacion: Mapped[date] = mapped_column(
        Date,
        comment="Fecha de negocio de la evaluación de provisión.",
    )
    categoria_riesgo: Mapped[str] = mapped_column(
        CATEGORIA_RIESGO,
        comment=(
            "Categoría A–E declarada para esta evaluación; el método se documenta por separado."
        ),
    )
    base_expuesta: Mapped[Decimal] = mapped_column(
        IMPORTE_COP,
        comment="Exposición en COP utilizada para estimar la provisión.",
    )
    metodo: Mapped[str] = mapped_column(
        String(100),
        comment="Nombre del método de provisión documentado para esta evaluación.",
    )
    version_metodo: Mapped[str] = mapped_column(
        String(40),
        comment="Versión del método, conservada para reproducir el cálculo.",
    )
    fuente: Mapped[str] = mapped_column(
        Text,
        comment="URL o referencia documental que respalda el dato o método.",
    )
    parametros_calculo: Mapped[dict] = mapped_column(
        JSONB,
        server_default=text("'{}'::jsonb"),
        comment="Parámetros del cálculo como objeto JSON, sin credenciales.",
    )
    monto_provision: Mapped[Decimal] = mapped_column(
        IMPORTE_COP,
        comment="Pérdida estimada en COP; no supera la base expuesta.",
    )
    creado_en: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=text("CURRENT_TIMESTAMP"),
        comment="Instante de creación con zona horaria.",
    )

    credito: Mapped[Credito] = relationship(back_populates="provisiones")
    asiento: Mapped[AsientoContable | None] = relationship(viewonly=True)


class EventoAuditoria(base_datos.Model):
    __tablename__ = "eventos_auditoria"
    __table_args__ = (
        ForeignKeyConstraint(
            ["credito_id"],
            ["creditos.id"],
            name="eventos_auditoria_credito_id_fkey",
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            (
                "(valores_anteriores IS NULL OR jsonb_typeof(valores_anteriores) = "
                "'object'::text) AND (valores_nuevos IS NULL OR "
                "jsonb_typeof(valores_nuevos) = 'object'::text)"
            ),
            name="auditoria_valores_objeto",
        ),
        CheckConstraint("btrim(entidad::text) <> ''::text", name="eventos_auditoria_entidad_check"),
        Index("idx_auditoria_credito_fecha", "credito_id", "registrado_en"),
        Index("idx_auditoria_entidad", "entidad", "identificador_entidad"),
        {
            "comment": (
                "Registro de cambios y motivos; no admite actualización ni eliminación ordinaria."
            )
        },
    )

    id: Mapped[UUID] = mapped_column(
        Uuid,
        server_default=text("gen_random_uuid()"),
        primary_key=True,
        comment="Identificador UUID generado por PostgreSQL cuando no se proporciona.",
    )
    credito_id: Mapped[UUID | None] = mapped_column(
        Uuid,
        comment="Crédito al que pertenece el registro.",
    )
    entidad: Mapped[str] = mapped_column(
        String(80),
        comment="Nombre de la entidad afectada por la operación auditada.",
    )
    identificador_entidad: Mapped[str] = mapped_column(
        Text,
        comment="Identificador de la fila afectada, conservado como texto.",
    )
    accion: Mapped[str] = mapped_column(
        String(80),
        comment="Operación registrada en la auditoría.",
    )
    actor: Mapped[str] = mapped_column(
        String(150),
        comment="Identidad de quien ejecutó la operación.",
    )
    motivo: Mapped[str] = mapped_column(
        Text,
        comment="Razón de la operación o corrección.",
    )
    valores_anteriores: Mapped[dict | None] = mapped_column(
        JSONB(none_as_null=True),
        comment=("Objeto JSON con campos pertinentes antes del cambio; puede ser nulo al crear."),
    )
    valores_nuevos: Mapped[dict | None] = mapped_column(
        JSONB(none_as_null=True),
        comment=(
            "Objeto JSON con campos pertinentes después del cambio; puede ser nulo al eliminar."
        ),
    )
    registrado_en: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=text("CURRENT_TIMESTAMP"),
        comment="Instante de registro con zona horaria.",
    )

    credito: Mapped[Credito | None] = relationship()
