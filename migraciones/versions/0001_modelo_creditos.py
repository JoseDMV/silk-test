"""Modelo inicial de créditos y contabilidad."""

from pathlib import Path

from alembic import context, op

revision = "0001_modelo_creditos"
down_revision = None
branch_labels = None
depends_on = None


def ejecutar_sql(nombre: str) -> None:
    ruta = Path(__file__).resolve().parents[2] / "base_datos" / nombre
    contenido = ruta.read_text()
    if context.is_offline_mode():
        op.execute(contenido)
    else:
        conexion = op.get_bind().connection.driver_connection
        conexion.execute(contenido, prepare=False)


def upgrade() -> None:
    ejecutar_sql("001_esquema.sql")


def downgrade() -> None:
    ejecutar_sql("001_revertir.sql")
