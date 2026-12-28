from alembic import context
from sqlalchemy import create_engine, pool

from aplicacion.extensiones import base_datos
from aplicacion.modelos import configurar_modelos
from utilidades.configuracion_bd import obtener_url


def ejecutar_migraciones() -> None:
    configurar_modelos()
    url = obtener_url()
    if context.is_offline_mode():
        context.configure(
            url=url,
            target_metadata=base_datos.metadata,
            compare_server_default=True,
            literal_binds=True,
            dialect_opts={"paramstyle": "named"},
        )
        with context.begin_transaction():
            context.run_migrations()
        return
    motor = create_engine(url, poolclass=pool.NullPool)
    try:
        with motor.connect() as conexion:
            context.configure(
                connection=conexion,
                target_metadata=base_datos.metadata,
                compare_server_default=True,
            )
            with context.begin_transaction():
                context.run_migrations()
    finally:
        motor.dispose()


ejecutar_migraciones()
