import json
import logging
import sys
from datetime import UTC, datetime
from time import perf_counter
from uuid import uuid4

from flask import Flask, g, request

CAMPOS_REGISTRO = (
    "id_solicitud",
    "metodo",
    "ruta",
    "estado_http",
    "duracion_ms",
    "tipo_error",
    "modo_demostracion",
    "fecha_negocio",
)


class FormatoJSON(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        contenido = {
            "fecha": datetime.fromtimestamp(record.created, UTC).isoformat(),
            "nivel": record.levelname,
            "evento": record.getMessage(),
        }
        for campo in CAMPOS_REGISTRO:
            if hasattr(record, campo):
                contenido[campo] = getattr(record, campo)
        return json.dumps(contenido, ensure_ascii=False)


def configurar_registros(aplicacion: Flask) -> None:
    salida = logging.StreamHandler(sys.stdout)
    salida.setFormatter(FormatoJSON())
    aplicacion.logger.handlers.clear()
    aplicacion.logger.addHandler(salida)
    aplicacion.logger.setLevel(logging.INFO)
    aplicacion.logger.propagate = False

    @aplicacion.before_request
    def iniciar_solicitud():
        g.id_solicitud = str(uuid4())
        g.inicio_solicitud = perf_counter()

    @aplicacion.after_request
    def registrar_solicitud(respuesta):
        respuesta.headers["X-Request-ID"] = g.id_solicitud
        contexto = {}
        if aplicacion.config["MODO_DEMOSTRACION"]:
            contexto = {
                "modo_demostracion": True,
                "fecha_negocio": aplicacion.config["FECHA_DEMOSTRACION"].isoformat(),
            }
        aplicacion.logger.info(
            "solicitud_http",
            extra={
                **contexto,
                "id_solicitud": g.id_solicitud,
                "metodo": request.method,
                "ruta": str(request.url_rule) if request.url_rule else "ruta_desconocida",
                "estado_http": respuesta.status_code,
                "duracion_ms": round((perf_counter() - g.inicio_solicitud) * 1000, 3),
            },
        )
        return respuesta
