from utilidades.preparar_demostracion import CLIENTE_DEMO


def crear_prestamo(aplicacion, tasa="0", plazo=1, cliente_id=CLIENTE_DEMO):
    respuesta = aplicacion.test_client().post(
        "/api/v1/loans",
        json={
            "cliente_id": str(cliente_id),
            "monto": "1000.00",
            "tasa": tasa,
            "tipo_tasa": "NMV",
            "plazo_meses": plazo,
            "modalidad_pago": "cuota_fija",
        },
    )
    assert respuesta.status_code == 201, respuesta.json
    return respuesta.json["credito"]["id"]


def pagar(aplicacion, credito_id, monto="100.00", referencia="pago-1", medio="PSE", **campos):
    return aplicacion.test_client().post(
        f"/api/v1/loans/{credito_id}/payments",
        json={
            "monto": monto,
            "medio_pago": medio,
            "referencia_pago": referencia,
            **campos,
        },
    )
