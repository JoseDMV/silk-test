import os
from collections.abc import Mapping
from typing import Any

from flask import Flask

from aplicacion.errores import registrar_errores
from aplicacion.extensiones import base_datos
from aplicacion.json_decimal import ProveedorJSONDecimal
from aplicacion.modelos import configurar_modelos
from aplicacion.politicas import validar_limite_endeudamiento
from aplicacion.registros import configurar_registros
from aplicacion.rutas.creditos import creditos
from aplicacion.rutas.diagnostico import diagnostico
from utilidades.configuracion_bd import obtener_url


def crear_aplicacion(configuracion: Mapping[str, Any] | None = None) -> Flask:
    aplicacion = Flask(__name__)
    aplicacion.json = ProveedorJSONDecimal(aplicacion)
    aplicacion.json.sort_keys = False
    aplicacion.config.from_mapping(
        SQLALCHEMY_TRACK_MODIFICATIONS=False,
        SQLALCHEMY_ENGINE_OPTIONS={
            "pool_pre_ping": True,
            "hide_parameters": True,
            "connect_args": {"connect_timeout": 3, "options": "-c statement_timeout=3000"},
        },
        MAX_CONTENT_LENGTH=1024 * 1024,
    )
    if configuracion is not None:
        aplicacion.config.update(configuracion)
    if not aplicacion.config.get("SQLALCHEMY_DATABASE_URI"):
        aplicacion.config["SQLALCHEMY_DATABASE_URI"] = obtener_url()

    aplicacion.config["LIMITE_ENDEUDAMIENTO"] = validar_limite_endeudamiento(
        aplicacion.config.get("LIMITE_ENDEUDAMIENTO", os.getenv("LIMITE_ENDEUDAMIENTO", "0.35"))
    )
    base_datos.init_app(aplicacion)
    configurar_modelos()
    configurar_registros(aplicacion)
    registrar_errores(aplicacion)
    aplicacion.register_blueprint(diagnostico, url_prefix="/api/v1")
    aplicacion.register_blueprint(creditos, url_prefix="/api/v1")
    return aplicacion
