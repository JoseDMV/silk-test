"""Compara auxiliares y contabilidad en una transacción de solo lectura."""

from datetime import date
from pathlib import Path

from sqlalchemy import func, select, text

from aplicacion.modelos import AsientoContable, Credito
from aplicacion.servicios.causacion import proyectar_intereses
from aplicacion.servicios.errores import ErrorOperacion

CONSULTAS = Path(__file__).resolve().parents[2] / "ejercicio5/consultas"
NOMBRES_CONSULTAS = (
    "asientos_descuadrados",
    "capital_inconsistente",
    "cartera_vs_libro",
    "creditos_mora_mayor_30",
    "pagos_duplicados",
    "pagos_sin_cuadre",
    "referencias_conflictivas",
)


def revisar_intereses(sesion, credito, fecha_corte: date) -> dict:
    resultado = {"faltantes": [], "diferencias": []}
    proyeccion = proyectar_intereses(sesion, credito, fecha_corte, historico=True)
    existentes = {cargo.referencia_origen: cargo for cargo in proyeccion.cargos}
    for esperado in proyeccion.intereses:
        cargo = existentes.get(esperado.referencia)
        detalle = {
            "credito_id": str(credito.id),
            "cuota_id": str(esperado.cuota.id),
            "fecha": esperado.fecha.isoformat(),
            "concepto": esperado.concepto,
            "referencia": esperado.referencia,
            "importe_esperado": esperado.importe,
            "base_capital": esperado.base,
            "fin_de_semana": esperado.fecha.weekday() >= 5,
            "certificacion_id": str(esperado.certificacion.id),
        }
        if cargo is None and esperado.importe > 0:
            resultado["faltantes"].append(detalle)
        elif cargo is not None and (
            cargo.importe != esperado.importe
            or cargo.cuota_id != esperado.cuota.id
            or cargo.concepto != esperado.concepto
            or cargo.fecha_causacion != esperado.fecha
        ):
            resultado["diferencias"].append(
                {**detalle, "cargo_id": str(cargo.id), "importe_registrado": cargo.importe}
            )
    return resultado


def diagnosticar(sesion, fecha_corte: date, maximo_creditos: int = 100) -> dict:
    if not 1 <= maximo_creditos <= 1000:
        raise ValueError("El máximo de créditos debe estar entre 1 y 1000.")
    informe = {
        "fecha_corte": fecha_corte.isoformat(),
        "solo_lectura": True,
        "advertencias": [
            "Estado y saldo registrados son actuales; un corte anterior no reconstruye esos campos."
        ],
        "consultas": {},
        "intereses": {
            "creditos_revisados": 0,
            "creditos_pendientes": 0,
            "faltantes": [],
            "diferencias": [],
            "errores_proyeccion": [],
        },
    }
    with sesion.begin():
        sesion.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY"))
        sesion.execute(text("SET LOCAL statement_timeout = '15s'"))
        for nombre in NOMBRES_CONSULTAS:
            archivo = CONSULTAS / f"{nombre}.sql"
            filas = sesion.execute(
                text(archivo.read_text()), {"fecha_corte": fecha_corte}
            ).mappings()
            informe["consultas"][archivo.stem] = [dict(fila) for fila in filas]
        informe["asientos_legados_sustituidos"] = [
            {"id": str(identificador), "asiento_sustituto_id": str(sustituto)}
            for identificador, sustituto in sesion.execute(
                select(AsientoContable.id, AsientoContable.asiento_sustituto_id)
                .where(
                    AsientoContable.asiento_sustituto_id.is_not(None),
                    AsientoContable.fecha_contable <= fecha_corte,
                )
                .order_by(AsientoContable.id)
            )
        ]
        consulta = select(Credito).where(Credito.fecha_desembolso <= fecha_corte)
        total = sesion.scalar(select(func.count()).select_from(consulta.subquery()))
        creditos = sesion.scalars(consulta.order_by(Credito.id).limit(maximo_creditos)).all()
        revision = informe["intereses"]
        revision["creditos_pendientes"] = max(0, total - len(creditos))
        for credito in creditos:
            try:
                hallazgos = revisar_intereses(sesion, credito, fecha_corte)
                for clave in ("faltantes", "diferencias"):
                    revision[clave].extend(hallazgos[clave])
                revision["creditos_revisados"] += 1
            except ErrorOperacion as error:
                revision["errores_proyeccion"].append(
                    {"credito_id": str(credito.id), "codigo": error.codigo, "mensaje": str(error)}
                )
    incompleto = bool(revision["errores_proyeccion"] or revision["creditos_pendientes"])
    cantidad = sum(len(filas) for filas in informe["consultas"].values())
    cantidad += len(revision["faltantes"]) + len(revision["diferencias"])
    informe["resumen"] = {
        "hallazgos": cantidad,
        "estado": "incompleto"
        if incompleto
        else ("con_hallazgos" if cantidad else "sin_hallazgos"),
    }
    return informe
