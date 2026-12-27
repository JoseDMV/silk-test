from alembic import context
from sqlalchemy import create_engine, pool

from utilidades.configuracion_bd import obtener_url


def ejecutar_migraciones() -> None:
    url = obtener_url()
    if context.is_offline_mode():
        context.configure(url=url, literal_binds=True, dialect_opts={"paramstyle": "named"})
        with context.begin_transaction():
            context.run_migrations()
        return
    motor = create_engine(url, poolclass=pool.NullPool)
    try:
        with motor.connect() as conexion:
            context.configure(connection=conexion, target_metadata=None)
            with context.begin_transaction():
                context.run_migrations()
    finally:
        motor.dispose()


ejecutar_migraciones()
