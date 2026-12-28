from sqlalchemy import Numeric
from sqlalchemy.dialects.postgresql import DOMAIN, ENUM

IMPORTE_COP = DOMAIN("importe_cop", Numeric(18, 2), create_type=False)
TASA_DECIMAL = DOMAIN("tasa_decimal", Numeric(18, 12), create_type=False)

CATEGORIA_RIESGO = ENUM(
    "A",
    "B",
    "C",
    "D",
    "E",
    name="categoria_riesgo",
    create_type=False,
)

CONCEPTO_CARGO = ENUM(
    "costas_judiciales",
    "seguro",
    "interes_mora",
    "interes_corriente",
    "capital",
    name="concepto_cargo",
    create_type=False,
)

ESTADO_ASIENTO = ENUM(
    "borrador",
    "confirmado",
    name="estado_asiento",
    create_type=False,
)

ESTADO_CREDITO = ENUM(
    "radicado",
    "aprobado",
    "desembolsado",
    "al_dia",
    "en_mora",
    "reestructurado",
    "castigado",
    "pagado",
    name="estado_credito",
    create_type=False,
)

MEDIO_PAGO = ENUM(
    "PSE",
    "CONSIGNACION",
    "DEBITO_AUTOMATICO",
    "CORRESPONSAL_BANCARIO",
    name="medio_pago",
    create_type=False,
)

MODALIDAD_PAGO = ENUM(
    "cuota_fija",
    "abono_constante_capital",
    name="modalidad_pago",
    create_type=False,
)

NATURALEZA_CONTABLE = ENUM(
    "debito",
    "credito",
    name="naturaleza_contable",
    create_type=False,
)

TIPO_CUENTA = ENUM(
    "activo",
    "pasivo",
    "patrimonio",
    "ingreso",
    "gasto",
    "costo",
    "orden",
    name="tipo_cuenta",
    create_type=False,
)

TIPO_DOCUMENTO = ENUM(
    "CC",
    "CE",
    "NIT",
    "PASAPORTE",
    name="tipo_documento",
    create_type=False,
)

TIPO_EVENTO_CONTABLE = ENUM(
    "desembolso",
    "causacion",
    "recaudo",
    "provision",
    "ajuste",
    "reversion",
    name="tipo_evento_contable",
    create_type=False,
)

TIPO_TASA = ENUM(
    "EA",
    "NMV",
    name="tipo_tasa",
    create_type=False,
)
