import json
from datetime import date
from decimal import Decimal
from uuid import UUID

from sqlalchemy import select

from aplicacion import crear_aplicacion
from aplicacion.extensiones import base_datos
from aplicacion.modelos import Cliente, CuentaContable, TasaUsura
from utilidades.configuracion_bd import RAIZ

CLIENTE_DEMO = UUID("11111111-1111-4111-8111-111111111111")


def cargar_datos_demostracion(sesion) -> dict:
    catalogo = json.loads((RAIZ / "datos_iniciales/cuentas_contables.json").read_text())
    tasas = json.loads((RAIZ / "datos_iniciales/tasas_usura.json").read_text())
    cuentas_nuevas = 0
    tasas_nuevas = 0
    with sesion.begin():
        for valores in catalogo["cuentas"]:
            cuenta = sesion.get(CuentaContable, valores["codigo"])
            if cuenta is None:
                sesion.add(CuentaContable(**valores, permite_movimiento=True))
                cuentas_nuevas += 1
            elif any(getattr(cuenta, campo) != valor for campo, valor in valores.items()):
                raise ValueError(
                    f"La cuenta {cuenta.codigo} no coincide con el catálogo documentado."
                )
            elif not cuenta.permite_movimiento:
                raise ValueError(f"La cuenta {cuenta.codigo} no permite movimientos.")
        for valores in tasas:
            datos = dict(valores)
            datos["vigente_desde"] = date.fromisoformat(datos["vigente_desde"])
            datos["vigente_hasta"] = date.fromisoformat(datos["vigente_hasta"])
            datos["tasa_efectiva_anual"] = Decimal(datos["tasa_efectiva_anual"])
            tasa = sesion.scalar(
                select(TasaUsura).where(
                    TasaUsura.modalidad_credito == datos["modalidad_credito"],
                    TasaUsura.vigente_desde == datos["vigente_desde"],
                    TasaUsura.vigente_hasta == datos["vigente_hasta"],
                )
            )
            if tasa is None:
                sesion.add(TasaUsura(**datos))
                tasas_nuevas += 1
            elif any(getattr(tasa, campo) != valor for campo, valor in datos.items()):
                raise ValueError("La certificación existente difiere de la fuente documentada.")
        cliente = sesion.get(Cliente, CLIENTE_DEMO)
        if cliente is None:
            sesion.add(
                Cliente(
                    id=CLIENTE_DEMO,
                    tipo_documento="CC",
                    numero_documento="9000000001",
                    nombre="Cliente de demostración",
                    correo="demo@example.invalid",
                    ciudad="Bogotá",
                    scoring=750,
                    categoria_riesgo="A",
                    ingresos_mensuales=Decimal("20000000.00"),
                    gastos_mensuales=Decimal("5000000.00"),
                    otras_cuotas_mensuales=Decimal("0.00"),
                )
            )
        elif cliente.numero_documento != "9000000001" or cliente.tipo_documento != "CC":
            raise ValueError("El identificador de demostración pertenece a otro cliente.")
    return {
        "cliente_id": str(CLIENTE_DEMO),
        "cuentas_nuevas": cuentas_nuevas,
        "certificaciones_nuevas": tasas_nuevas,
    }


def preparar_demostracion() -> None:
    aplicacion = crear_aplicacion()
    with aplicacion.app_context():
        resultado = cargar_datos_demostracion(base_datos.session)
        print("Datos de demostración preparados; no se creó ningún crédito.")
        print(json.dumps(resultado, indent=2, ensure_ascii=False))
        print("Las certificaciones se usan solo dentro de la vigencia indicada en sus archivos.")


if __name__ == "__main__":
    preparar_demostracion()
