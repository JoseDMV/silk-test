"""Muestra el estado del esquema local sin modificar sus datos."""

from sqlalchemy import create_engine, text

from utilidades.configuracion_bd import obtener_url


def principal() -> None:
    motor = create_engine(obtener_url())
    try:
        with motor.connect() as conexion:
            version = conexion.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
            tablas = conexion.execute(
                text(
                    "SELECT c.relname AS tabla, count(a.attnum) AS columnas "
                    "FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace "
                    "JOIN pg_attribute a ON a.attrelid=c.oid "
                    "WHERE n.nspname='public' AND c.relkind='r' "
                    "AND c.relname <> 'alembic_version' AND a.attnum>0 AND NOT a.attisdropped "
                    "GROUP BY c.relname ORDER BY c.relname"
                )
            ).all()
            print(f"Migración aplicada: {version}")
            print(f"Tablas del negocio: {len(tablas)}")
            for tabla, columnas in tablas:
                print(f"  {tabla}: {columnas} columnas")
            print("Importes: NUMERIC(18,2); tasas: NUMERIC(18,12).")
            print("Esquema local disponible; las reglas de la API se implementarán después.")
    finally:
        motor.dispose()


if __name__ == "__main__":
    principal()
