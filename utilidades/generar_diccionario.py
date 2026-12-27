"""Genera el diccionario desde el catálogo de PostgreSQL."""

from pathlib import Path

from sqlalchemy import create_engine, text

from utilidades.configuracion_bd import RAIZ, obtener_url


def celda(valor: object) -> str:
    return str(valor).replace("|", "\\|").replace("\n", " ")


def generar_diccionario(destino: Path) -> None:
    motor = create_engine(obtener_url())
    lineas = [
        "# Diccionario de la base de datos",
        "",
        "Generado desde PostgreSQL mediante `uv run python -m utilidades.generar_diccionario`.",
        "Incluye las tablas del negocio; `alembic_version` es metadato interno de migraciones.",
        "",
        "Los importes están en COP. Las tasas se guardan como fracciones: `0.24` representa 24 %.",
        "Las fechas de negocio son `DATE`; los instantes de registro utilizan `TIMESTAMPTZ`.",
        "Las columnas generadas se calculan en PostgreSQL y no se envían en un INSERT o UPDATE.",
        "",
        "## Dominios reutilizables",
        "",
    ]
    try:
        with motor.connect() as conexion:
            dominios = conexion.execute(
                text("""
                SELECT t.typname AS nombre,
                       format_type(t.typbasetype, t.typtypmod) AS tipo,
                       obj_description(t.oid, 'pg_type') AS descripcion,
                       pg_get_constraintdef(c.oid) AS restriccion
                FROM pg_type t JOIN pg_namespace n ON n.oid = t.typnamespace
                LEFT JOIN pg_constraint c ON c.contypid = t.oid
                WHERE n.nspname = 'public' AND t.typtype = 'd'
                ORDER BY t.typname
            """)
            ).mappings()
            for dominio in dominios:
                lineas += [
                    f"- **`{dominio['nombre']}`**: `{dominio['tipo']}`. {dominio['descripcion']}",
                    f"  Restricción: `{dominio['restriccion']}`.",
                ]
            lineas += ["", "## Enumeraciones", "", "| Tipo | Valores admitidos |", "| --- | --- |"]
            enumeraciones = conexion.execute(
                text("""
                SELECT t.typname AS nombre,
                       string_agg(e.enumlabel, ', ' ORDER BY e.enumsortorder) AS valores
                FROM pg_type t JOIN pg_namespace n ON n.oid = t.typnamespace
                JOIN pg_enum e ON e.enumtypid = t.oid
                WHERE n.nspname = 'public' GROUP BY t.typname ORDER BY t.typname
            """)
            ).mappings()
            for enumeracion in enumeraciones:
                lineas.append(f"| `{enumeracion['nombre']}` | {enumeracion['valores']} |")
            tablas = (
                conexion.execute(
                    text("""
                SELECT c.oid, c.relname AS nombre,
                       obj_description(c.oid, 'pg_class') AS descripcion
                FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
                WHERE n.nspname = 'public' AND c.relkind = 'r'
                  AND c.relname <> 'alembic_version'
                ORDER BY c.relname
            """)
                )
                .mappings()
                .all()
            )
            lineas += ["", "## Tablas del negocio", "", "| Tabla | Propósito |", "| --- | --- |"]
            for tabla in tablas:
                lineas.append(f"| `{tabla['nombre']}` | {tabla['descripcion']} |")
            for tabla in tablas:
                lineas += ["", f"## `{tabla['nombre']}`", "", tabla["descripcion"] or "", ""]
                lineas += [
                    "| Columna | Tipo | Admite NULL | Predeterminado o cálculo | Descripción |",
                    "| --- | --- | --- | --- | --- |",
                ]
                columnas = conexion.execute(
                    text("""
                    SELECT a.attname AS nombre, format_type(a.atttypid, a.atttypmod) AS tipo,
                           a.attnotnull AS obligatoria, a.attgenerated AS generada,
                           pg_get_expr(d.adbin, d.adrelid) AS valor,
                           col_description(a.attrelid, a.attnum) AS descripcion
                    FROM pg_attribute a LEFT JOIN pg_attrdef d
                         ON d.adrelid = a.attrelid AND d.adnum = a.attnum
                    WHERE a.attrelid = :oid AND a.attnum > 0 AND NOT a.attisdropped
                    ORDER BY a.attnum
                """),
                    {"oid": tabla["oid"]},
                ).mappings()
                for columna in columnas:
                    valor = columna["valor"] or "—"
                    if columna["generada"]:
                        valor = "GENERADA: " + valor
                    valores = [
                        "`" + columna["nombre"] + "`",
                        "`" + columna["tipo"] + "`",
                        "No" if columna["obligatoria"] else "Sí",
                        "`" + valor + "`" if valor != "—" else valor,
                        columna["descripcion"] or "",
                    ]
                    lineas.append("| " + " | ".join(celda(v) for v in valores) + " |")
                restricciones = conexion.execute(
                    text("""
                    SELECT conname AS nombre, pg_get_constraintdef(oid) AS definicion
                    FROM pg_constraint WHERE conrelid = :oid ORDER BY conname
                """),
                    {"oid": tabla["oid"]},
                ).mappings()
                lineas += ["", "Restricciones y relaciones:", ""]
                for restriccion in restricciones:
                    lineas.append(f"- `{restriccion['nombre']}`: `{restriccion['definicion']}`.")
                indices = conexion.execute(
                    text("""
                    SELECT indexname, indexdef FROM pg_indexes
                    WHERE schemaname = 'public' AND tablename = :tabla ORDER BY indexname
                """),
                    {"tabla": tabla["nombre"]},
                ).mappings()
                lineas += ["", "Índices:", ""]
                for indice in indices:
                    lineas.append(f"- `{indice['indexname']}`: `{indice['indexdef']}`.")
                disparadores = (
                    conexion.execute(
                        text("""
                    SELECT tgname AS nombre, pg_get_triggerdef(oid) AS definicion
                    FROM pg_trigger WHERE tgrelid = :oid AND NOT tgisinternal ORDER BY tgname
                """),
                        {"oid": tabla["oid"]},
                    )
                    .mappings()
                    .all()
                )
                if disparadores:
                    lineas += ["", "Validaciones por trigger:", ""]
                    for disparador in disparadores:
                        lineas.append(f"- `{disparador['nombre']}`: `{disparador['definicion']}`.")
            lineas += [
                "",
                "## Validaciones entre registros",
                "",
                (
                    "- El crédito se bloquea al escribir pagos, cargos, aplicaciones y asientos. "
                    "Esto serializa las operaciones del mismo crédito."
                ),
                (
                    "- Al confirmar la transacción, cada pago debe estar aplicado por completo y "
                    "ningún cargo puede estar sobrepagado."
                ),
                (
                    "- Un asiento empieza en borrador mientras se agregan sus líneas. Antes del "
                    "commit debe pasar a confirmado, tener al menos dos líneas y cuadrar."
                ),
                (
                    "- Los asientos confirmados y sus movimientos no se editan. Las correcciones se"
                    " realizan mediante reversión y nuevos registros."
                ),
                "- La auditoría admite INSERT, pero rechaza UPDATE y DELETE ordinarios.",
                "",
                "## Reglas que corresponden al servicio de la API",
                "",
                (
                    "La selección de la tasa vigente, su comparación con la tasa del crédito, la "
                    "capacidad de endeudamiento, la ausencia de otros créditos en mora, el orden de"
                    " imputación y la reconstrucción de saldo_capital se implementarán en la capa "
                    "de negocio. Las tablas guardan los datos y las restricciones de integridad "
                    "descritas arriba; este esquema no ejecuta esas decisiones automáticamente."
                ),
                "",
                (
                    "Las protecciones se aplican al DML ordinario. El propietario de la base puede "
                    "cambiar el esquema o ejecutar TRUNCATE; la aplicación de producción utilizará "
                    "permisos restringidos."
                ),
                "",
                "Referencia del diseño: [modelo_datos.md](modelo_datos.md).",
            ]
        destino.parent.mkdir(parents=True, exist_ok=True)
        destino.write_text("\n".join(lineas) + "\n")
        print(f"Diccionario generado: {destino.relative_to(RAIZ)}")
    finally:
        motor.dispose()


if __name__ == "__main__":
    generar_diccionario(RAIZ / "documentacion/diccionario_base_datos.md")
