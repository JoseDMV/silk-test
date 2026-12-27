import os
from contextlib import contextmanager
from uuid import uuid4

import psycopg
import pytest
from alembic import command
from alembic.config import Config
from psycopg import sql

from utilidades.configuracion_bd import RAIZ, obtener_url


def parametros_conexion(url):
    return {
        "host": url.host,
        "port": url.port,
        "user": url.username,
        "password": url.password,
        "dbname": url.database,
    }


@contextmanager
def usar_base_migraciones(url):
    anterior = os.environ.get("DATABASE_URL")
    os.environ["DATABASE_URL"] = url.render_as_string(hide_password=False)
    try:
        yield Config(str(RAIZ / "alembic.ini"))
    finally:
        if anterior is None:
            os.environ.pop("DATABASE_URL", None)
        else:
            os.environ["DATABASE_URL"] = anterior


@contextmanager
def crear_base_temporal():
    origen = obtener_url()
    nombre = "creditos_pruebas_" + uuid4().hex[:12]
    destino = origen.set(database=nombre)
    with psycopg.connect(**parametros_conexion(origen), autocommit=True) as administracion:
        administracion.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(nombre)))
    try:
        yield destino
    finally:
        with psycopg.connect(**parametros_conexion(origen), autocommit=True) as administracion:
            administracion.execute(
                "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                "WHERE datname = %s AND pid <> pg_backend_pid()",
                (nombre,),
            )
            administracion.execute(sql.SQL("DROP DATABASE {}").format(sql.Identifier(nombre)))


@pytest.fixture(scope="session")
def base_pruebas():
    with crear_base_temporal() as url:
        with usar_base_migraciones(url) as configuracion:
            command.upgrade(configuracion, "head")
        yield url


@pytest.fixture
def conexion(base_pruebas):
    assert base_pruebas.database.startswith("creditos_pruebas_")
    with psycopg.connect(**parametros_conexion(base_pruebas), autocommit=True) as limpieza:
        tablas = limpieza.execute(
            "SELECT tablename FROM pg_tables WHERE schemaname = 'public' "
            "AND tablename <> 'alembic_version'"
        ).fetchall()
        limpieza.execute(
            sql.SQL("TRUNCATE {} CASCADE").format(
                sql.SQL(", ").join(sql.Identifier(fila[0]) for fila in tablas)
            )
        )
    with psycopg.connect(**parametros_conexion(base_pruebas)) as resultado:
        resultado.execute(
            "INSERT INTO cuentas_contables(codigo,nombre,naturaleza,tipo_cuenta) VALUES "
            "('PRUEBA_CAJA','Caja de prueba','debito','activo'),"
            "('PRUEBA_CARTERA','Cartera de prueba','debito','activo'),"
            "('PRUEBA_INTERESES','Intereses de prueba','credito','ingreso')"
        )
        resultado.commit()
        yield resultado
