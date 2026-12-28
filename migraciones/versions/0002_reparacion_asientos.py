"""Trazabilidad de sustituciones de asientos heredados inválidos."""

from pathlib import Path

from alembic import context, op

revision = "0002_reparacion_asientos"
down_revision = "0001_modelo_creditos"
branch_labels = None
depends_on = None


def ejecutar_sql(nombre: str) -> None:
    contenido = (Path(__file__).resolve().parents[2] / "base_datos" / nombre).read_text()
    if context.is_offline_mode():
        op.execute(contenido)
    else:
        op.get_bind().connection.driver_connection.execute(contenido, prepare=False)


def upgrade() -> None:
    ejecutar_sql("002_reparacion_asientos.sql")


def downgrade() -> None:
    ejecutar_sql("002_revertir.sql")
