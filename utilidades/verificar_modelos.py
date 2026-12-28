from sqlalchemy import func, select

from aplicacion import crear_aplicacion
from aplicacion.extensiones import base_datos


def verificar_modelos() -> None:
    aplicacion = crear_aplicacion()
    with aplicacion.app_context():
        mapeos = sorted(base_datos.Model.registry.mappers, key=lambda mapeo: mapeo.local_table.name)
        print(f"Modelos SQLAlchemy registrados: {len(mapeos)}")
        for mapeo in mapeos:
            modelo = mapeo.class_
            cantidad = base_datos.session.scalar(select(func.count()).select_from(modelo))
            print(f"  {modelo.__name__} -> {mapeo.local_table.name}: {cantidad} registros")
        print("Verificación de lectura completada; no se crearon registros.")


if __name__ == "__main__":
    verificar_modelos()
