from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import TYPE_CHECKING
from uuid import UUID

from sqlalchemy import (
    Boolean,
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
from sqlalchemy.orm import Mapped, mapped_column, relationship

from aplicacion.extensiones import base_datos
from aplicacion.modelos.tipos import (
    ESTADO_ASIENTO,
    IMPORTE_COP,
    NATURALEZA_CONTABLE,
    TIPO_CUENTA,
    TIPO_EVENTO_CONTABLE,
)

if TYPE_CHECKING:
    from aplicacion.modelos.cartera import Credito


class CuentaContable(base_datos.Model):
    __tablename__ = "cuentas_contables"
    __table_args__ = (
        CheckConstraint("btrim(codigo::text) <> ''::text", name="cuentas_contables_codigo_check"),
        CheckConstraint("btrim(nombre::text) <> ''::text", name="cuentas_contables_nombre_check"),
        {
            "comment": (
                "Catálogo de cuentas contables; los códigos se verifican antes de cargar datos."
            )
        },
    )

    codigo: Mapped[str] = mapped_column(
        String(20),
        primary_key=True,
        comment="Código de la cuenta como texto.",
    )
    nombre: Mapped[str] = mapped_column(
        String(150),
        comment="Nombre de la persona o razón social.",
    )
    naturaleza: Mapped[str] = mapped_column(
        NATURALEZA_CONTABLE,
        comment="Naturaleza débito o crédito de la cuenta.",
    )
    tipo_cuenta: Mapped[str] = mapped_column(
        TIPO_CUENTA,
        comment="Clasificación general de la cuenta contable.",
    )
    permite_movimiento: Mapped[bool] = mapped_column(
        Boolean,
        server_default=text("true"),
        comment="Indica si la cuenta admite líneas contables.",
    )

    movimientos: Mapped[list[MovimientoContable]] = relationship(
        back_populates="cuenta", passive_deletes="all"
    )


class AsientoContable(base_datos.Model):
    __tablename__ = "asientos_contables"
    __table_args__ = (
        UniqueConstraint("id", "credito_id", name="asiento_identidad_credito"),
        UniqueConstraint(
            "credito_id", "tipo_evento", "referencia_origen", name="asiento_origen_unico"
        ),
        UniqueConstraint("asiento_revertido_id", name="asiento_reversion_unica"),
        ForeignKeyConstraint(
            ["asiento_revertido_id", "credito_id"],
            ["asientos_contables.id", "asientos_contables.credito_id"],
            name="asiento_reversion_mismo_credito",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["credito_id"],
            ["creditos.id"],
            name="asientos_contables_credito_id_fkey",
            ondelete="RESTRICT",
        ),
        UniqueConstraint("asiento_sustituto_id", name="asiento_sustituto_unico"),
        ForeignKeyConstraint(
            ["asiento_sustituto_id", "credito_id"],
            ["asientos_contables.id", "asientos_contables.credito_id"],
            name="asiento_sustituto_mismo_credito",
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            "asiento_sustituto_id IS NULL OR asiento_sustituto_id <> id",
            name="asiento_sustituto_distinto",
        ),
        CheckConstraint(
            (
                "(tipo_evento = 'reversion'::tipo_evento_contable) = "
                "(asiento_revertido_id IS NOT NULL) AND (asiento_revertido_id IS NULL OR "
                "asiento_revertido_id <> id)"
            ),
            name="asiento_reversion_valida",
        ),
        CheckConstraint(
            "btrim(referencia_origen::text) <> ''::text",
            name="asientos_contables_referencia_origen_check",
        ),
        Index("idx_asientos_fecha", "credito_id", "fecha_contable"),
        {
            "comment": (
                "Cabecera de un evento contable; solo persisten asientos confirmados y cuadrados."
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
    tipo_evento: Mapped[str] = mapped_column(
        TIPO_EVENTO_CONTABLE,
        comment="Desembolso, causación, recaudo, provisión, ajuste o reversión.",
    )
    referencia_origen: Mapped[str] = mapped_column(
        String(200),
        comment="Clave estable del evento, para no duplicarlo al reprocesar.",
    )
    fecha_contable: Mapped[date] = mapped_column(
        Date,
        comment="Fecha de negocio del asiento.",
    )
    descripcion: Mapped[str] = mapped_column(
        Text,
        comment="Descripción del evento o movimiento.",
    )
    estado: Mapped[str] = mapped_column(
        ESTADO_ASIENTO,
        server_default=text("'borrador'::estado_asiento"),
        comment=(
            "Borrador durante el armado; debe confirmarse antes del commit y después es inmutable."
        ),
    )
    asiento_revertido_id: Mapped[UUID | None] = mapped_column(
        Uuid,
        comment=("Asiento original del mismo crédito; requerido únicamente para una reversión."),
    )
    creado_en: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=text("CURRENT_TIMESTAMP"),
        comment="Instante de creación con zona horaria.",
    )

    asiento_sustituto_id: Mapped[UUID | None] = mapped_column(
        Uuid,
        comment=(
            "Sustituto de un asiento heredado inválido, conservado sin editar sus líneas; "
            "el mayor utiliza el sustituto."
        ),
    )

    credito: Mapped[Credito] = relationship(back_populates="asientos")
    movimientos: Mapped[list[MovimientoContable]] = relationship(
        back_populates="asiento", passive_deletes="all"
    )


class MovimientoContable(base_datos.Model):
    __tablename__ = "movimientos_contables"
    __table_args__ = (
        ForeignKeyConstraint(
            ["asiento_id"],
            ["asientos_contables.id"],
            name="movimientos_contables_asiento_id_fkey",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["codigo_cuenta"],
            ["cuentas_contables.codigo"],
            name="movimientos_contables_codigo_cuenta_fkey",
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            (
                "debito::numeric > 0::numeric AND credito::numeric = 0::numeric OR "
                "credito::numeric > 0::numeric AND debito::numeric = 0::numeric"
            ),
            name="movimiento_un_solo_lado",
        ),
        Index("idx_movimientos_asiento", "asiento_id"),
        Index("idx_movimientos_cuenta", "codigo_cuenta"),
        {"comment": "Débitos y créditos que componen un asiento."},
    )

    id: Mapped[UUID] = mapped_column(
        Uuid,
        server_default=text("gen_random_uuid()"),
        primary_key=True,
        comment="Identificador UUID generado por PostgreSQL cuando no se proporciona.",
    )
    asiento_id: Mapped[UUID] = mapped_column(
        Uuid,
        comment=(
            "Asiento contable que reconoce el evento; debe pertenecer al mismo "
            "crédito cuando aplica."
        ),
    )
    codigo_cuenta: Mapped[str] = mapped_column(
        String(20),
        comment="Cuenta del catálogo en la que se registra la línea.",
    )
    debito: Mapped[Decimal] = mapped_column(
        IMPORTE_COP,
        server_default=text("0"),
        comment="Importe en el debe; positivo únicamente si el crédito de la línea es cero.",
    )
    credito: Mapped[Decimal] = mapped_column(
        IMPORTE_COP,
        server_default=text("0"),
        comment="Importe en el haber; positivo únicamente si el débito de la línea es cero.",
    )
    descripcion: Mapped[str] = mapped_column(
        Text,
        server_default=text("''::text"),
        comment="Descripción del evento o movimiento.",
    )

    asiento: Mapped[AsientoContable] = relationship(back_populates="movimientos")
    cuenta: Mapped[CuentaContable] = relationship(back_populates="movimientos")
