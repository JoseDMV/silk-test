from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from threading import Barrier

import psycopg
import pytest
from alembic import command

from pruebas.ayudas_bd import crear_asiento, crear_cargo, preparar_credito, registrar_pago
from pruebas.conftest import crear_base_temporal, parametros_conexion, usar_base_migraciones

pytestmark = pytest.mark.integracion


def prueba_existen_doce_tablas_y_comentarios(conexion):
    tablas = conexion.execute(
        "SELECT count(*) FROM pg_tables WHERE schemaname='public' "
        "AND tablename <> 'alembic_version'"
    ).fetchone()[0]
    assert tablas == 12
    sin_comentario = conexion.execute(
        "SELECT count(*) FROM pg_attribute a JOIN pg_class c ON c.oid=a.attrelid "
        "JOIN pg_namespace n ON n.oid=c.relnamespace "
        "WHERE n.nspname='public' AND c.relkind='r' AND c.relname <> 'alembic_version' "
        "AND a.attnum>0 AND NOT a.attisdropped "
        "AND col_description(c.oid,a.attnum) IS NULL"
    ).fetchone()[0]
    assert sin_comentario == 0


def prueba_importes_conservan_precision_decimal(conexion):
    resultado = conexion.execute("SELECT 0.1::importe_cop + 0.2::importe_cop").fetchone()[0]
    assert resultado == Decimal("0.30")


@pytest.mark.parametrize("valor", ["-0.01", "NaN"])
def prueba_rechaza_importes_invalidos(conexion, valor):
    with pytest.raises(psycopg.errors.CheckViolation):
        conexion.execute("SELECT %s::importe_cop", (valor,))


def prueba_documento_de_cliente_no_se_duplica(conexion):
    preparar_credito(conexion)
    with pytest.raises(psycopg.errors.UniqueViolation):
        conexion.execute(
            "INSERT INTO clientes(tipo_documento,numero_documento,nombre,ciudad,correo,"
            "scoring,categoria_riesgo,ingresos_mensuales) "
            "SELECT tipo_documento,numero_documento,nombre,ciudad,correo,"
            "scoring,categoria_riesgo,ingresos_mensuales FROM clientes LIMIT 1"
        )


def prueba_vigencias_de_tasa_no_se_superponen(conexion):
    preparar_credito(conexion)
    with pytest.raises(psycopg.errors.ExclusionViolation):
        conexion.execute(
            "INSERT INTO tasas_usura(modalidad_credito,vigente_desde,vigente_hasta,"
            "tasa_efectiva_anual,fuente,referencia_certificacion) "
            "VALUES ('consumo_prueba','2026-03-31','2026-04-30',0.31,'prueba','segunda')"
        )


def prueba_vigencias_consecutivas_son_validas(conexion):
    preparar_credito(conexion)
    conexion.execute(
        "INSERT INTO tasas_usura(modalidad_credito,vigente_desde,vigente_hasta,"
        "tasa_efectiva_anual,fuente,referencia_certificacion) "
        "VALUES ('consumo_prueba','2026-04-01','2026-04-30',0.31,'prueba','segunda')"
    )
    conexion.commit()


def prueba_tasa_efectiva_se_genera_desde_nmv(conexion):
    credito, _ = preparar_credito(conexion)
    resultado = conexion.execute(
        "UPDATE creditos SET tasa_original=0.24,tipo_tasa='NMV' WHERE id=%s "
        "RETURNING tasa_efectiva_anual",
        (credito,),
    ).fetchone()[0]
    esperado = ((Decimal(1) + Decimal("0.24") / 12) ** 12 - 1).quantize(Decimal("0.000000000001"))
    assert resultado == esperado


def prueba_total_de_cuota_se_calcula_en_la_base(conexion):
    _, cuota = preparar_credito(conexion)
    valor = conexion.execute(
        "UPDATE cuotas SET interes_corriente=2,seguro_vida=1,otros_conceptos=3 "
        "WHERE id=%s RETURNING valor_total",
        (cuota,),
    ).fetchone()[0]
    assert valor == Decimal("106.00")


def prueba_no_se_repite_numero_de_cuota(conexion):
    credito, _ = preparar_credito(conexion)
    with pytest.raises(psycopg.errors.UniqueViolation):
        conexion.execute(
            "INSERT INTO cuotas(credito_id,numero,fecha_vencimiento,abono_capital,"
            "saldo_capital_proyectado) VALUES (%s,1,'2026-04-01',100,0)",
            (credito,),
        )


def prueba_cargo_no_puede_usar_cuota_de_otro_credito(conexion):
    credito, _ = preparar_credito(conexion)
    _, otra_cuota = preparar_credito(conexion)
    with pytest.raises(psycopg.errors.ForeignKeyViolation):
        crear_cargo(conexion, credito, otra_cuota)


def prueba_aplicacion_no_cruza_creditos(conexion):
    credito, _ = preparar_credito(conexion)
    otro_credito, otra_cuota = preparar_credito(conexion)
    cargo = crear_cargo(conexion, otro_credito, otra_cuota)
    with pytest.raises(psycopg.errors.ForeignKeyViolation):
        registrar_pago(conexion, credito, cargo)


def prueba_pago_parcial_conserva_el_detalle(conexion):
    credito, cuota = preparar_credito(conexion)
    cargo = crear_cargo(conexion, credito, cuota)
    pago = registrar_pago(conexion, credito, cargo, "40.00")
    conexion.commit()
    fila = conexion.execute(
        "SELECT p.monto,a.importe_aplicado,c.importe-a.importe_aplicado "
        "FROM pagos p JOIN aplicaciones_pago a ON a.pago_id=p.id "
        "JOIN cargos c ON c.id=a.cargo_id WHERE p.id=%s",
        (pago,),
    ).fetchone()
    assert fila == (Decimal("40.00"), Decimal("40.00"), Decimal("60.00"))


def prueba_referencia_pago_no_se_duplica(conexion):
    credito, cuota = preparar_credito(conexion)
    cargo = crear_cargo(conexion, credito, cuota)
    registrar_pago(conexion, credito, cargo, "30.00", referencia="PSE-0001")
    conexion.commit()
    with pytest.raises(psycopg.errors.UniqueViolation):
        registrar_pago(conexion, credito, cargo, "30.00", referencia="PSE-0001")


def prueba_pago_debe_aplicarse_completo_al_commit(conexion):
    credito, cuota = preparar_credito(conexion)
    cargo = crear_cargo(conexion, credito, cuota)
    registrar_pago(conexion, credito, cargo, "40.00", aplicado="20.00")
    with pytest.raises(psycopg.errors.CheckViolation):
        conexion.commit()


def prueba_cargo_no_admite_sobrepago(conexion):
    credito, cuota = preparar_credito(conexion)
    cargo = crear_cargo(conexion, credito, cuota)
    registrar_pago(conexion, credito, cargo, "110.00")
    with pytest.raises(psycopg.errors.CheckViolation):
        conexion.commit()


def prueba_reducir_cargo_pagado_no_elude_validacion(conexion):
    credito, cuota = preparar_credito(conexion)
    cargo = crear_cargo(conexion, credito, cuota)
    registrar_pago(conexion, credito, cargo, "80.00")
    conexion.commit()
    conexion.execute("UPDATE cargos SET importe=50 WHERE id=%s", (cargo,))
    with pytest.raises(psycopg.errors.CheckViolation):
        conexion.commit()


def prueba_pago_requiere_asiento_de_recaudo(conexion):
    credito, cuota = preparar_credito(conexion)
    cargo = crear_cargo(conexion, credito, cuota)
    registrar_pago(conexion, credito, cargo, evento="desembolso")
    with pytest.raises(psycopg.errors.CheckViolation):
        conexion.commit()


@pytest.mark.parametrize("confirmar,haber", [(False, "100.00"), (True, "99.00")])
def prueba_asiento_incompleto_no_persiste(conexion, confirmar, haber):
    credito, _ = preparar_credito(conexion)
    crear_asiento(conexion, credito, confirmar=confirmar, haber=haber)
    with pytest.raises(psycopg.errors.CheckViolation):
        conexion.commit()


def prueba_asiento_sin_lineas_no_persiste(conexion):
    credito, _ = preparar_credito(conexion)
    conexion.execute(
        "INSERT INTO asientos_contables(credito_id,tipo_evento,referencia_origen,"
        "fecha_contable,descripcion,estado) VALUES (%s,'desembolso','sin-lineas',"
        "'2026-03-01','prueba','confirmado')",
        (credito,),
    )
    with pytest.raises(psycopg.errors.CheckViolation):
        conexion.commit()


@pytest.mark.parametrize("operacion", ["cabecera", "linea", "eliminar"])
def prueba_asiento_confirmado_es_inmutable(conexion, operacion):
    credito, _ = preparar_credito(conexion)
    asiento = crear_asiento(conexion, credito)
    conexion.commit()
    consultas = {
        "cabecera": "UPDATE asientos_contables SET descripcion='cambio' WHERE id=%s",
        "linea": "UPDATE movimientos_contables SET debito=50 WHERE asiento_id=%s AND debito>0",
        "eliminar": "DELETE FROM asientos_contables WHERE id=%s",
    }
    with pytest.raises(psycopg.errors.ObjectNotInPrerequisiteState):
        conexion.execute(consultas[operacion], (asiento,))


@pytest.mark.parametrize("operacion", ["UPDATE", "DELETE"])
def prueba_auditoria_no_admite_cambios(conexion, operacion):
    identificador = conexion.execute(
        "INSERT INTO eventos_auditoria(entidad,identificador_entidad,accion,actor,motivo) "
        "VALUES ('clientes','prueba','crear','prueba','verificacion') RETURNING id"
    ).fetchone()[0]
    conexion.commit()
    consulta = (
        "UPDATE eventos_auditoria SET motivo='cambio' WHERE id=%s"
        if operacion == "UPDATE"
        else "DELETE FROM eventos_auditoria WHERE id=%s"
    )
    with pytest.raises(psycopg.errors.ObjectNotInPrerequisiteState):
        conexion.execute(consulta, (identificador,))


def prueba_pagos_concurrentes_no_sobrepagan(conexion, base_pruebas):
    credito, cuota = preparar_credito(conexion)
    cargo = crear_cargo(conexion, credito, cuota)
    conexion.commit()
    barrera = Barrier(2)

    def intentar_pago():
        with psycopg.connect(**parametros_conexion(base_pruebas)) as simultanea:
            simultanea.execute("SET lock_timeout = '10s'")
            barrera.wait(timeout=10)
            try:
                registrar_pago(simultanea, credito, cargo, "80.00")
                simultanea.commit()
                return "aceptado"
            except psycopg.errors.CheckViolation:
                simultanea.rollback()
                return "rechazado"

    with ThreadPoolExecutor(max_workers=2) as ejecutor:
        resultados = list(ejecutor.map(lambda _: intentar_pago(), range(2)))
    assert sorted(resultados) == ["aceptado", "rechazado"]
    aplicado = conexion.execute(
        "SELECT sum(importe_aplicado) FROM aplicaciones_pago WHERE cargo_id=%s", (cargo,)
    ).fetchone()[0]
    assert aplicado == Decimal("80.00")


def prueba_migracion_se_revierte_y_reaplica():
    with crear_base_temporal() as url:
        with usar_base_migraciones(url) as configuracion:
            command.upgrade(configuracion, "head")
            command.downgrade(configuracion, "base")
            with psycopg.connect(**parametros_conexion(url)) as conexion:
                cantidad = conexion.execute(
                    "SELECT count(*) FROM pg_tables WHERE schemaname='public' "
                    "AND tablename <> 'alembic_version'"
                ).fetchone()[0]
                assert cantidad == 0
            command.upgrade(configuracion, "head")
            with psycopg.connect(**parametros_conexion(url)) as conexion:
                cantidad = conexion.execute(
                    "SELECT count(*) FROM pg_tables WHERE schemaname='public' "
                    "AND tablename <> 'alembic_version'"
                ).fetchone()[0]
                assert cantidad == 12
