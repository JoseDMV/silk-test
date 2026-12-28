from datetime import date
from decimal import Decimal
from uuid import uuid4

import pytest
from alembic import command
from sqlalchemy import func, inspect, select
from sqlalchemy.exc import IntegrityError

from aplicacion import crear_aplicacion
from aplicacion.extensiones import base_datos
from aplicacion.modelos import (
    AsientoContable,
    Cliente,
    Credito,
    Cuota,
    EventoAuditoria,
    MovimientoContable,
    Pago,
    ProvisionCartera,
)
from pruebas.ayudas_bd import crear_cargo, preparar_credito, registrar_pago
from pruebas.conftest import usar_base_migraciones

pytestmark = pytest.mark.integracion


@pytest.fixture
def sesion(conexion, base_pruebas):
    aplicacion = crear_aplicacion({"TESTING": True, "SQLALCHEMY_DATABASE_URI": base_pruebas})
    with aplicacion.app_context():
        try:
            yield base_datos.session
        finally:
            base_datos.session.rollback()
            base_datos.session.remove()
            base_datos.engine.dispose()


def nuevo_cliente(**cambios):
    valores = {
        "tipo_documento": "CC",
        "numero_documento": uuid4().hex[:20],
        "nombre": "Cliente de prueba",
        "correo": "prueba@example.invalid",
        "ciudad": "Bogotá",
        "scoring": 700,
        "categoria_riesgo": "A",
        "ingresos_mensuales": Decimal("5000000.00"),
    }
    valores.update(cambios)
    return Cliente(**valores)


def prueba_modelos_cubren_columnas_y_restricciones_del_esquema(sesion):
    inspector = inspect(base_datos.engine)
    tablas = set(inspector.get_table_names()) - {"alembic_version"}
    assert tablas == set(base_datos.metadata.tables)
    for tabla in base_datos.metadata.sorted_tables:
        columnas = {columna["name"]: columna for columna in inspector.get_columns(tabla.name)}
        assert set(tabla.columns.keys()) == set(columnas)
        for columna in tabla.columns:
            assert columna.nullable == columnas[columna.name]["nullable"]
            assert columna.comment == columnas[columna.name]["comment"]
        assert set(tabla.primary_key.columns.keys()) == set(
            inspector.get_pk_constraint(tabla.name)["constrained_columns"]
        )
        assert {restriccion.name for restriccion in tabla.foreign_key_constraints} == {
            restriccion["name"] for restriccion in inspector.get_foreign_keys(tabla.name)
        }


def prueba_alembic_no_propone_cambios_para_los_modelos(base_pruebas):
    with usar_base_migraciones(base_pruebas) as configuracion:
        command.check(configuracion)


def prueba_orm_guarda_relaciones_y_recibe_columnas_generadas(sesion):
    cliente = nuevo_cliente()
    credito = Credito(
        cliente=cliente,
        monto_solicitado=Decimal("1000.00"),
        tasa_original=Decimal("0.24"),
        tipo_tasa="NMV",
        plazo_meses=1,
        modalidad_pago="cuota_fija",
    )
    cuota = Cuota(
        credito=credito,
        numero=1,
        fecha_vencimiento=date(2027, 1, 27),
        abono_capital=Decimal("1000.00"),
        interes_corriente=Decimal("20.00"),
        seguro_vida=Decimal("2.00"),
        saldo_capital_proyectado=Decimal("0.00"),
    )
    sesion.add(cuota)
    sesion.flush()
    assert credito.id is not None
    assert credito.estado == "radicado"
    assert credito.saldo_capital == Decimal("0.00")
    assert credito.tasa_efectiva_anual == Decimal("0.268241794563")
    assert cuota.valor_total == Decimal("1022.00")
    assert isinstance(cliente.ingresos_mensuales, Decimal)
    assert cliente.creado_en.tzinfo is not None
    identificador = cliente.id
    sesion.commit()
    sesion.expire_all()
    guardado = sesion.get(Cliente, identificador)
    assert guardado.creditos[0].cuotas[0].valor_total == Decimal("1022.00")
    assert guardado.creditos[0].cliente is guardado


def prueba_orm_no_evade_unicidad_y_recupera_sesion_tras_error(sesion):
    documento = uuid4().hex[:20]
    sesion.add_all(
        [nuevo_cliente(numero_documento=documento), nuevo_cliente(numero_documento=documento)]
    )
    with pytest.raises(IntegrityError):
        sesion.commit()
    sesion.rollback()
    cantidad = sesion.scalar(
        select(func.count()).select_from(Cliente).where(Cliente.numero_documento == documento)
    )
    assert cantidad == 0


def prueba_asiento_orm_se_construye_en_borrador_y_confirma_completo(sesion, conexion):
    credito, _ = preparar_credito(conexion)
    conexion.commit()
    asiento = AsientoContable(
        credito_id=credito,
        tipo_evento="desembolso",
        referencia_origen=uuid4().hex,
        fecha_contable=date(2026, 3, 1),
        descripcion="Asiento de prueba ORM",
    )
    sesion.add(asiento)
    sesion.flush()
    assert asiento.estado == "borrador"
    asiento.movimientos.extend(
        [
            MovimientoContable(codigo_cuenta="PRUEBA_CARTERA", debito=Decimal("100.00")),
            MovimientoContable(codigo_cuenta="PRUEBA_CAJA", credito=Decimal("100.00")),
        ]
    )
    sesion.flush()
    asiento.estado = "confirmado"
    sesion.commit()
    assert len(asiento.movimientos) == 2
    assert sum(linea.debito for linea in asiento.movimientos) == Decimal("100.00")
    assert sum(linea.credito for linea in asiento.movimientos) == Decimal("100.00")


def prueba_orm_consulta_pago_y_aplicaciones_del_mismo_credito(sesion, conexion):
    credito, cuota = preparar_credito(conexion)
    cargo = crear_cargo(conexion, credito, cuota)
    identificador = registrar_pago(conexion, credito, cargo, monto="40.00")
    conexion.commit()
    pago = sesion.get(Pago, identificador)
    assert pago.monto == Decimal("40.00")
    assert pago.asiento.estado == "confirmado"
    assert pago.aplicaciones[0].importe_aplicado == Decimal("40.00")
    assert pago.aplicaciones[0].cargo.id == cargo
    assert pago.aplicaciones[0].pago is pago
    assert pago.aplicaciones[0].cargo.cuota.numero == 1


def prueba_orm_guarda_provision_y_auditoria_con_json(sesion, conexion):
    credito, _ = preparar_credito(conexion)
    conexion.commit()
    provision = ProvisionCartera(
        credito_id=credito,
        fecha_evaluacion=date(2026, 3, 31),
        categoria_riesgo="A",
        base_expuesta=Decimal("100.00"),
        metodo="metodo_de_prueba",
        version_metodo="1",
        fuente="Datos sintéticos, no un método regulatorio",
        parametros_calculo={"factor": "0.01"},
        monto_provision=Decimal("1.00"),
    )
    evento = EventoAuditoria(
        credito_id=credito,
        entidad="provisiones_cartera",
        identificador_entidad="prueba",
        accion="crear",
        actor="prueba",
        motivo="Comprobar persistencia JSON",
        valores_anteriores=None,
        valores_nuevos={"monto_provision": "1.00"},
    )
    sesion.add_all([provision, evento])
    sesion.commit()
    sesion.expire_all()
    assert provision.parametros_calculo == {"factor": "0.01"}
    assert provision.credito.id == credito
    assert evento.valores_anteriores is None
    assert evento.valores_nuevos == {"monto_provision": "1.00"}
    assert (
        sesion.scalar(
            select(EventoAuditoria.valores_anteriores.is_(None)).where(
                EventoAuditoria.id == evento.id
            )
        )
        is True
    )
