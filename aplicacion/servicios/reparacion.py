"""Reparación transaccional con simulación, respaldo en auditoría y control de cambios."""

import json
from collections import defaultdict
from datetime import date
from decimal import Decimal, localcontext
from hashlib import sha256
from uuid import UUID, uuid4

from sqlalchemy import delete, inspect, select, text

from aplicacion.modelos import (
    AplicacionPago,
    AsientoContable,
    Cargo,
    CuentaContable,
    Cuota,
    EventoAuditoria,
    Pago,
    TasaUsura,
)
from aplicacion.servicios.causacion import proyectar_intereses, registrar_interes
from aplicacion.servicios.contabilidad import (
    CUENTA_BANCOS,
    CUENTA_INGRESO_CORRIENTE,
    CUENTA_INGRESO_MORA,
    CUENTAS_CAPITAL,
    CUENTAS_INTERESES,
    cuenta_por_concepto,
    registrar_asiento,
)
from aplicacion.servicios.creditos import bloquear_credito
from aplicacion.servicios.diagnostico import CONSULTAS, NOMBRES_CONSULTAS, revisar_intereses
from aplicacion.servicios.idempotencia import bloquear_referencia
from aplicacion.servicios.imputacion import distribuir_pago
from aplicacion.servicios.saldos import consultar_saldos
from aplicacion.validaciones.pagos import SolicitudPago

CERO = Decimal("0.00")
INTERESES = ("interes_corriente", "interes_mora")


class ErrorReparacion(ValueError):
    pass


def serializar(valor):
    return json.loads(json.dumps(valor, default=str, sort_keys=True))


def campos(registro):
    return {
        columna.key: getattr(registro, columna.key) for columna in inspect(type(registro)).columns
    }


def datos_asiento(asiento):
    return {
        **campos(asiento),
        "movimientos": [
            campos(linea) for linea in sorted(asiento.movimientos, key=lambda m: str(m.id))
        ],
    }


def capturar_estado(sesion, credito, corte):
    datos = {"credito": campos(credito)}
    for nombre, modelo in (
        ("cuotas", Cuota),
        ("cargos", Cargo),
        ("pagos", Pago),
        ("aplicaciones", AplicacionPago),
        ("asientos", AsientoContable),
    ):
        registros = sesion.scalars(select(modelo).where(modelo.credito_id == credito.id)).all()
        filas = [datos_asiento(r) if modelo is AsientoContable else campos(r) for r in registros]
        datos[nombre] = sorted(filas, key=lambda f: json.dumps(serializar(f), sort_keys=True))
    datos["certificaciones"] = [
        campos(tasa)
        for tasa in sesion.scalars(
            select(TasaUsura)
            .where(
                TasaUsura.modalidad_credito == "consumo_ordinario",
                TasaUsura.vigente_desde <= corte,
                TasaUsura.vigente_hasta >= credito.fecha_desembolso,
            )
            .order_by(TasaUsura.id)
            .with_for_update(read=True)
        )
    ]
    datos["cuentas"] = [
        campos(cuenta)
        for cuenta in sesion.scalars(
            select(CuentaContable).order_by(CuentaContable.codigo).with_for_update(read=True)
        )
    ]
    return serializar(datos)


def vector(lineas):
    resultado = defaultdict(lambda: [CERO, CERO])
    for cuenta, debe, haber in lineas:
        resultado[cuenta][0] += debe
        resultado[cuenta][1] += haber
    return dict(resultado)


def lineas_asiento(asiento):
    return [(m.codigo_cuenta, m.debito, m.credito) for m in asiento.movimientos]


def asiento_valido(asiento):
    lineas = lineas_asiento(asiento)
    return (
        asiento.estado == "confirmado"
        and len(lineas) >= 2
        and sum(debe for _, debe, _ in lineas) == sum(haber for _, _, haber in lineas)
    )


class Reparador:
    def __init__(self, sesion, credito, corte, actor, motivo):
        self.sesion = sesion
        self.credito = credito
        self.corte = corte
        self.actor = actor
        self.motivo = motivo
        self.lote = str(uuid4())
        self.acciones = []

    def auditar(self, entidad, identificador, accion, antes, despues):
        self.sesion.add(
            EventoAuditoria(
                credito_id=self.credito.id,
                entidad=entidad,
                identificador_entidad=str(identificador),
                accion=accion,
                actor=self.actor,
                motivo=self.motivo,
                valores_anteriores=serializar(antes),
                valores_nuevos=serializar({"lote": self.lote, **despues}),
            )
        )
        self.acciones.append({"accion": accion, "entidad": entidad, "id": str(identificador)})

    def revertir(self, original):
        if not asiento_valido(original) or original.asiento_sustituto_id is not None:
            raise ErrorReparacion("Solo se revierte un asiento vigente y balanceado.")
        existente = self.sesion.scalar(
            select(AsientoContable.id).where(AsientoContable.asiento_revertido_id == original.id)
        )
        if existente:
            raise ErrorReparacion("El asiento ya está revertido; se requiere revisar su origen.")
        reverso = registrar_asiento(
            self.sesion,
            self.credito.id,
            "reversion",
            f"reversion:{original.id}",
            original.fecha_contable,
            "Reversión por reparación auditada",
            [(cuenta, haber, debe) for cuenta, debe, haber in lineas_asiento(original)],
            asiento_revertido_id=original.id,
        )
        self.auditar(
            "asientos_contables",
            original.id,
            "revertir_asiento",
            datos_asiento(original),
            {"asiento_reversion_id": str(reverso.id)},
        )
        return reverso

    def normalizar_asiento(self, original, lineas):
        if original.asiento_sustituto_id is not None:
            raise ErrorReparacion(
                "El registro apunta a un asiento sustituido; revisar sus referencias."
            )
        if asiento_valido(original) and vector(lineas_asiento(original)) == vector(lineas):
            return original
        if asiento_valido(original):
            self.revertir(original)
        nuevo = registrar_asiento(
            self.sesion,
            self.credito.id,
            "ajuste",
            f"reparar:{original.id}",
            original.fecha_contable,
            "Regeneración desde los hechos de cartera",
            lineas,
        )
        if not asiento_valido(original):
            self.auditar(
                "asientos_contables",
                original.id,
                "sustituir_asiento_legado",
                datos_asiento(original),
                {"asiento_sustituto_id": str(nuevo.id)},
            )
            self.sesion.flush()
            original.asiento_sustituto_id = nuevo.id
            self.sesion.flush()
        else:
            self.auditar(
                "asientos_contables",
                original.id,
                "regenerar_asiento",
                datos_asiento(original),
                {"asiento_nuevo_id": str(nuevo.id)},
            )
        return nuevo

    def lineas_recaudo(self, pago, aplicaciones):
        acumulado = defaultdict(lambda: CERO)
        for cargo, importe in aplicaciones:
            acumulado[cuenta_por_concepto(cargo.concepto, self.credito.riesgo_evaluado)] += importe
        if sum(acumulado.values(), CERO) != pago.monto:
            raise ErrorReparacion("Las aplicaciones del pago no cubren su importe completo.")
        return [(CUENTA_BANCOS, pago.monto, CERO)] + [
            (cuenta, CERO, importe) for cuenta, importe in sorted(acumulado.items())
        ]

    def registrar_intereses_hasta(self, fecha, identificadores):
        proyeccion = proyectar_intereses(
            self.sesion, self.credito, fecha, historico=True, bloquear_certificaciones=True
        )
        existentes = {g.referencia_origen: g for g in proyeccion.cargos}
        for calculo in proyeccion.intereses:
            if calculo.referencia in existentes:
                continue
            if calculo.importe == 0:
                continue
            registrar_interes(
                self.sesion,
                self.credito,
                calculo.cuota,
                calculo.fecha,
                calculo.concepto,
                calculo.importe,
                existentes,
                None,
                calculo.base,
                calculo.tasa,
                calculo.certificacion,
                referencia_asiento=f"reparacion:{self.lote}:{calculo.referencia}",
                id_cargo=identificadores.get(calculo.referencia),
            )

    def reconstruir(self, pagos, descartados):
        cargos = self.sesion.scalars(select(Cargo).where(Cargo.credito_id == self.credito.id)).all()
        anteriores = [g for g in cargos if g.concepto in INTERESES]
        identificadores = {g.referencia_origen: g.id for g in anteriores}
        grupos = defaultdict(list)
        for cargo in anteriores:
            grupos[cargo.asiento_id].append(cargo)
        if any(g.asiento_id in grupos and g.concepto not in INTERESES for g in cargos):
            raise ErrorReparacion(
                "Un asiento mezcla capital e intereses; requiere análisis específico."
            )
        self.sesion.execute(
            delete(AplicacionPago).where(AplicacionPago.credito_id == self.credito.id)
        )
        for pago in descartados:
            fuente = self.sesion.get(AsientoContable, pago.asiento_id)
            # Las aplicaciones originales se conservan en la instantánea del lote.
            originales = self.aplicaciones_originales[pago.id]
            ajustado = self.normalizar_asiento(fuente, self.lineas_recaudo(pago, originales))
            self.revertir(ajustado)
            self.auditar(
                "pagos",
                pago.id,
                "retirar_pago_duplicado",
                {
                    **campos(pago),
                    "aplicaciones": [
                        {"cargo_id": str(cargo.id), "importe": importe}
                        for cargo, importe in originales
                    ],
                },
                {
                    "soporte": self.soportes[(pago.medio_pago, pago.referencia_pago)],
                    "pago_conservado_id": self.elegidos[(pago.medio_pago, pago.referencia_pago)],
                    "asiento_cancelado_id": str(ajustado.id),
                },
            )
            self.sesion.delete(pago)
        self.sesion.flush()
        for identificador, asociados in grupos.items():
            original = self.sesion.get(AsientoContable, identificador)
            if not asiento_valido(original):
                acumulado = defaultdict(lambda: [CERO, CERO])
                for cargo in asociados:
                    acumulado[CUENTAS_INTERESES[self.credito.riesgo_evaluado]][0] += cargo.importe
                    ingreso = (
                        CUENTA_INGRESO_MORA
                        if cargo.concepto == "interes_mora"
                        else CUENTA_INGRESO_CORRIENTE
                    )
                    acumulado[ingreso][1] += cargo.importe
                original = self.normalizar_asiento(
                    original, [(cuenta, debe, haber) for cuenta, (debe, haber) in acumulado.items()]
                )
            self.revertir(original)
        if anteriores:
            self.sesion.execute(delete(Cargo).where(Cargo.id.in_([g.id for g in anteriores])))
        self.sesion.flush()
        self.credito.saldo_capital = self.credito.monto_aprobado
        for pago in pagos:
            self.registrar_intereses_hasta(pago.fecha_pago, identificadores)
            saldos = consultar_saldos(self.sesion, self.credito.id, pago.fecha_pago)
            if any(g.saldo < 0 for g in saldos):
                raise ErrorReparacion("Hay cargos sobrepagados durante la reconstrucción.")
            aplicaciones = distribuir_pago(pago.monto, saldos)
            original = self.sesion.get(AsientoContable, pago.asiento_id)
            nuevo = self.normalizar_asiento(original, self.lineas_recaudo(pago, aplicaciones))
            pago.asiento_id = nuevo.id
            for cargo, importe in aplicaciones:
                self.sesion.add(
                    AplicacionPago(
                        pago_id=pago.id,
                        cargo_id=cargo.cargo_id,
                        credito_id=self.credito.id,
                        importe_aplicado=importe,
                    )
                )
            self.sesion.flush()
        self.registrar_intereses_hasta(self.corte, identificadores)
        self.acciones.append(
            {"accion": "reconstruir_causacion_y_aplicaciones", "id": str(self.credito.id)}
        )

    def corregir_asientos_vigentes(self, pagos):
        cargos = self.sesion.scalars(select(Cargo).where(Cargo.credito_id == self.credito.id)).all()
        por_id = {g.id: g for g in cargos}
        capitales = [g for g in cargos if g.concepto == "capital"]
        origenes = {g.asiento_id for g in capitales}
        if len(origenes) != 1:
            raise ErrorReparacion("El origen contable del desembolso no es único.")
        original = self.sesion.get(AsientoContable, next(iter(origenes)))
        nuevo = self.normalizar_asiento(
            original,
            [
                (CUENTAS_CAPITAL[self.credito.riesgo_evaluado], self.credito.monto_aprobado, CERO),
                (CUENTA_BANCOS, CERO, self.credito.monto_aprobado),
            ],
        )
        for cargo in capitales:
            cargo.asiento_id = nuevo.id
        grupos = defaultdict(list)
        for cargo in cargos:
            if cargo.concepto in INTERESES:
                grupos[cargo.asiento_id].append(cargo)
        for identificador, asociados in grupos.items():
            acumulado = defaultdict(lambda: [CERO, CERO])
            for cargo in asociados:
                acumulado[CUENTAS_INTERESES[self.credito.riesgo_evaluado]][0] += cargo.importe
                ingreso = (
                    CUENTA_INGRESO_MORA
                    if cargo.concepto == "interes_mora"
                    else CUENTA_INGRESO_CORRIENTE
                )
                acumulado[ingreso][1] += cargo.importe
            original = self.sesion.get(AsientoContable, identificador)
            nuevo = self.normalizar_asiento(
                original, [(cuenta, debe, haber) for cuenta, (debe, haber) in acumulado.items()]
            )
            for cargo in asociados:
                cargo.asiento_id = nuevo.id
        for pago in pagos:
            aplicaciones = self.sesion.scalars(
                select(AplicacionPago).where(AplicacionPago.pago_id == pago.id)
            ).all()
            detalles = [(por_id[a.cargo_id], a.importe_aplicado) for a in aplicaciones]
            original = self.sesion.get(AsientoContable, pago.asiento_id)
            nuevo = self.normalizar_asiento(original, self.lineas_recaudo(pago, detalles))
            pago.asiento_id = nuevo.id
        self.sesion.flush()

    def actualizar_saldo_estado(self):
        saldos = consultar_saldos(self.sesion, self.credito.id, self.corte)
        if any(g.saldo < 0 for g in saldos):
            raise ErrorReparacion("No se puede confirmar un cargo sobrepagado.")
        saldo = sum((g.saldo for g in saldos if g.concepto == "capital"), CERO)
        estado = (
            "pagado"
            if not any(g.saldo > 0 for g in saldos)
            else (
                "en_mora"
                if any(g.saldo > 0 and g.fecha_exigibilidad < self.corte for g in saldos)
                else "al_dia"
            )
        )
        antes = {"saldo_capital": self.credito.saldo_capital, "estado": self.credito.estado}
        despues = {"saldo_capital": saldo, "estado": estado}
        if antes != despues:
            self.credito.saldo_capital = saldo
            self.credito.estado = estado
            self.auditar("creditos", self.credito.id, "actualizar_saldo_estado", antes, despues)
        self.sesion.flush()


def seleccionar_pagos(sesion, pagos, confirmaciones):
    grupos = defaultdict(list)
    for pago in pagos:
        grupos[(pago.medio_pago, pago.referencia_pago)].append(pago)
    conservar, retirar, soportes = [], [], {}
    for clave, grupo in grupos.items():
        globales = sesion.scalars(
            select(Pago).where(Pago.medio_pago == clave[0], Pago.referencia_pago == clave[1])
        ).all()
        if any(p.credito_id != grupo[0].credito_id for p in globales):
            raise ErrorReparacion("La referencia afecta otro crédito; requiere revisión conjunta.")
        if len(grupo) == 1:
            conservar.extend(grupo)
            continue
        if len({(p.monto, p.fecha_pago) for p in grupo}) != 1:
            raise ErrorReparacion(
                "La referencia tiene montos o fechas distintos; no se deduplica automáticamente."
            )
        decision = next(
            (d for d in confirmaciones if (d["medio_pago"], d["referencia_pago"]) == clave), None
        )
        if decision is None or not str(decision.get("soporte", "")).strip():
            raise ErrorReparacion("Cada duplicado requiere una selección y soporte de la pasarela.")
        elegido = UUID(decision["pago_conservar"])
        if elegido not in {p.id for p in grupo}:
            raise ErrorReparacion("El pago elegido no pertenece al grupo duplicado.")
        conservar.extend(p for p in grupo if p.id == elegido)
        retirar.extend(p for p in grupo if p.id != elegido)
        soportes[clave] = decision["soporte"]
    return conservar, retirar, soportes


def comprobar_reparacion(sesion, credito, corte, identificadores):
    fallos = {}
    for nombre in NOMBRES_CONSULTAS:
        filas = sesion.execute(
            text((CONSULTAS / f"{nombre}.sql").read_text()), {"fecha_corte": corte}
        ).mappings()
        propios = []
        for fila in filas:
            if fila.get("credito_id") == credito.id or any(
                p in identificadores for p in fila.get("pagos", [])
            ):
                propios.append(dict(fila))
        if propios:
            fallos[nombre] = serializar(propios)
    revision = revisar_intereses(sesion, credito, corte)
    if any(revision.values()) or fallos:
        raise ErrorReparacion(
            "La revisión posterior aún encuentra diferencias: "
            + json.dumps(serializar({**fallos, **revision}))
        )


def reparar_credito(
    sesion,
    credito_id,
    corte,
    actor,
    motivo,
    *,
    aplicar=False,
    huella_esperada=None,
    confirmaciones=None,
):
    if not actor.strip() or len(actor) > 150 or not motivo.strip():
        raise ErrorReparacion("Se requiere actor y motivo válidos.")
    if aplicar and not huella_esperada:
        raise ErrorReparacion("Aplicar requiere la huella de una simulación previa.")
    confirmaciones = [] if confirmaciones is None else confirmaciones
    requeridos = ("medio_pago", "referencia_pago", "pago_conservar", "soporte")
    if not isinstance(confirmaciones, list) or any(
        not isinstance(d, dict) or any(not isinstance(d.get(k), str) for k in requeridos)
        for d in confirmaciones
    ):
        raise ErrorReparacion(
            "Las confirmaciones deben contener los cuatro campos de texto requeridos."
        )
    claves = [(d["medio_pago"], d["referencia_pago"]) for d in confirmaciones]
    if len(claves) != len(set(claves)):
        raise ErrorReparacion("Solo se admite una decisión por canal y referencia.")
    with localcontext() as contexto, sesion.begin() as transaccion:
        contexto.prec = 50
        sesion.execute(text("SET LOCAL lock_timeout='3s'"))
        sesion.execute(text("SET LOCAL statement_timeout='15s'"))
        iniciales = sesion.scalars(select(Pago).where(Pago.credito_id == credito_id)).all()
        for pago in sorted(iniciales, key=lambda p: (p.medio_pago, p.referencia_pago)):
            bloquear_referencia(
                sesion,
                SolicitudPago(
                    monto=pago.monto,
                    medio_pago=pago.medio_pago,
                    referencia_pago=pago.referencia_pago,
                    fecha_pago=pago.fecha_pago,
                ),
            )
        credito = bloquear_credito(sesion, credito_id)
        if credito.fecha_desembolso is None or credito.estado in (
            "radicado",
            "aprobado",
            "castigado",
        ):
            raise ErrorReparacion("El estado del crédito requiere un procedimiento diferente.")
        if corte < credito.fecha_desembolso or (corte - credito.fecha_desembolso).days > 3660:
            raise ErrorReparacion(
                "El corte debe pertenecer al historial soportado, de hasta diez años."
            )
        pagos = sesion.scalars(
            select(Pago)
            .where(Pago.credito_id == credito_id)
            .order_by(Pago.fecha_pago, Pago.registrado_en, Pago.id)
            .with_for_update()
        ).all()
        if {p.id for p in pagos} != {p.id for p in iniciales}:
            raise ErrorReparacion("Cambió el conjunto de pagos; repetir la simulación.")
        if len(pagos) > 500 or any(p.fecha_pago > corte for p in pagos):
            raise ErrorReparacion(
                "No se admite un corte anterior a pagos ni más de quinientos pagos por lote."
            )
        antes = capturar_estado(sesion, credito, corte)
        if any(date.fromisoformat(g["fecha_causacion"]) > corte for g in antes["cargos"]):
            raise ErrorReparacion("El corte es anterior a cargos existentes.")
        plan = {
            "version": 1,
            "estado": antes,
            "fecha_corte": corte.isoformat(),
            "actor": actor,
            "motivo": motivo,
            "confirmaciones": confirmaciones or [],
        }
        huella = sha256(
            json.dumps(serializar(plan), sort_keys=True, separators=(",", ":")).encode()
        ).hexdigest()
        if huella_esperada is not None and huella != huella_esperada:
            raise ErrorReparacion(
                "Los datos cambiaron desde la simulación; no se aplicó la reparación."
            )
        validos, descartados, soportes = seleccionar_pagos(sesion, pagos, confirmaciones or [])
        reparador = Reparador(sesion, credito, corte, actor, motivo)
        reparador.soportes = soportes
        reparador.elegidos = {(p.medio_pago, p.referencia_pago): str(p.id) for p in validos}
        por_cargo = {
            g.id: g for g in sesion.scalars(select(Cargo).where(Cargo.credito_id == credito.id))
        }
        reparador.aplicaciones_originales = defaultdict(list)
        for aplicacion in sesion.scalars(
            select(AplicacionPago).where(AplicacionPago.credito_id == credito.id)
        ):
            reparador.aplicaciones_originales[aplicacion.pago_id].append(
                (por_cargo[aplicacion.cargo_id], aplicacion.importe_aplicado)
            )
        aplicaciones_incompletas = any(
            sum((importe for _, importe in reparador.aplicaciones_originales[p.id]), CERO)
            != p.monto
            for p in validos
        )
        aplicado_por_cargo = defaultdict(lambda: CERO)
        for aplicaciones in reparador.aplicaciones_originales.values():
            for cargo, importe in aplicaciones:
                aplicado_por_cargo[cargo.id] += importe
        sobrepagos = any(aplicado_por_cargo[g.id] > g.importe for g in por_cargo.values())
        reconstruir = bool(descartados or aplicaciones_incompletas or sobrepagos)
        revision = None if reconstruir else revisar_intereses(sesion, credito, corte)
        if reconstruir or any(revision.values()):
            reparador.reconstruir(validos, descartados)
        reparador.corregir_asientos_vigentes(validos)
        reparador.actualizar_saldo_estado()
        comprobar_reparacion(sesion, credito, corte, {p.id for p in pagos})
        sesion.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))
        despues = capturar_estado(sesion, credito, corte)
        if reparador.acciones:
            reparador.auditar(
                "creditos", credito.id, "reparar_cartera", antes, {"estado_final": despues}
            )
            sesion.flush()
        resultado = {
            "credito_id": str(credito.id),
            "fecha_corte": corte.isoformat(),
            "modo": "aplicado" if aplicar else "simulacion",
            "huella_inicial": huella,
            "acciones": reparador.acciones,
            "estado_anterior": antes,
            "estado_final": despues,
            "verificacion": "sin_diferencias",
        }
        if not aplicar:
            transaccion.rollback()
        return resultado
