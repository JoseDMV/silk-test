# Modelos SQLAlchemy

Este paso corresponde a la Parte 2 del PDF: traducir el esquema de la Parte 1 a modelos ORM.
Las doce tablas ya existen. Declarar sus clases no crea tablas nuevas ni ejecuta una migración.
La [creación de créditos](creacion_creditos.md) y [los pagos](pagos.md) ya utilizan estos modelos con elegibilidad y contabilidad.

## Archivos

| Archivo | Responsabilidad |
| --- | --- |
| `aplicacion/modelos/cartera.py` | `Cliente`, `TasaUsura`, `Credito`, `Cuota`, `Cargo`, `Pago` y `AplicacionPago`. |
| `aplicacion/modelos/contabilidad.py` | `CuentaContable`, `AsientoContable` y `MovimientoContable`. |
| `aplicacion/modelos/auditoria.py` | `ProvisionCartera` y `EventoAuditoria`. |
| `aplicacion/modelos/tipos.py` | Dominios monetarios y enumeraciones PostgreSQL reutilizables. |
| `aplicacion/modelos/__init__.py` | Importa las clases y ofrece `configurar_modelos()` para resolver sus relaciones. |
| `pruebas/integracion/prueba_modelos.py` | Comprueba los mapeos y la persistencia contra PostgreSQL real en una base temporal. |
| `utilidades/verificar_modelos.py` | Muestra las clases, sus tablas y cantidades de registros sin modificar datos. |

También se modificaron `aplicacion/__init__.py` para configurar los modelos al construir la
aplicación y `migraciones/env.py` para que Alembic conozca sus metadatos.
Las clases están declaradas explícitamente: su carga no necesita consultar la base.

## Clase, columna y relación

```python
class Cliente(base_datos.Model):
    __tablename__ = "clientes"
```

`Cliente` es una clase Python y `clientes` es su tabla. Un objeto representa una fila.
`base_datos.Model` aporta el registro de mapeos que utiliza la sesión de SQLAlchemy.

Ejemplo simplificado de una columna:

```python
ingresos_mensuales: Mapped[Decimal] = mapped_column(IMPORTE_COP)
```

`Mapped[Decimal]` indica que el atributo contiene un decimal. `mapped_column` describe la
columna y `IMPORTE_COP` reutiliza el dominio existente `NUMERIC(18,2)`. Una anotación como
`Mapped[str | None]` permite un valor nulo. Las columnas conservan sus comentarios SQL.

```python
creditos: Mapped[list[Credito]] = relationship(back_populates="cliente", passive_deletes="all")
```

`cliente.creditos` permite recorrer los préstamos del cliente. `back_populates` lo vincula
con el atributo inverso `credito.cliente`. La clave foránea es la que exige la relación en
PostgreSQL; `relationship` ofrece navegación y coordinación de objetos en Python.
`passive_deletes="all"` deja que PostgreSQL aplique las reglas de borrado, en lugar de
intentar eliminar o desvincular automáticamente registros financieros dependientes.

Algunas relaciones, como `pago.aplicaciones` o `cargo.asiento`, usan `viewonly=True`.
Sirven para consultar las referencias compuestas sin que varias relaciones intenten
escribir sobre el mismo `credito_id`. Para crear esos registros se asignarán expresamente
sus identificadores dentro del servicio y de una única transacción; modificar una colección
`viewonly` no genera escrituras.

## Restricciones y valores generados

`__table_args__` contiene las restricciones, claves foráneas e índices del esquema.
Las referencias compuestas conservan la regla de que una cuota, cargo, pago y asiento
asociados deben pertenecer al mismo crédito.

`Computed` marca columnas calculadas por PostgreSQL: la tasa efectiva anual del crédito
y el total de una cuota. No se envían valores manuales para ellas. SQLAlchemy puede
recuperarlas al insertar o refrescar el objeto.

`server_default` indica valores que genera PostgreSQL, como UUID, fechas y estado inicial.
`server_onupdate=FetchedValue()` indica que un trigger actualiza la marca de tiempo;
no crea ni sustituye ese trigger.

Los dominios y ENUM usan `create_type=False`, pues ya fueron creados por la migración SQL.
Los triggers de integridad siguen siendo responsabilidad de las migraciones, no del ORM.
Por eso el arranque de la aplicación no llama a `create_all()`; usarlo como sustituto de
Alembic no instalaría las funciones y los triggers requeridos.

En los campos JSON opcionales de auditoría, `JSONB(none_as_null=True)` convierte `None`
en un `NULL` SQL. Es distinto del valor JSON `null`: el esquema admite un objeto JSON o
la ausencia de datos, por ejemplo cuando todavía no existía un valor anterior.

## Sesión y transacción

La sesión agrupa los objetos que se consultan o modifican:

- `add()` incorpora un objeto nuevo a la sesión.
- `flush()` envía las operaciones pendientes a PostgreSQL, pero todavía no confirma la transacción. Permite obtener UUID y valores generados.
- `commit()` confirma la operación completa; aquí también se comprueban las restricciones diferidas.
- `rollback()` revierte la transacción ante un fallo.

La prueba de contabilidad demuestra el orden necesario para armar un asiento:

```python
sesion.add(asiento)
sesion.flush()  # Crea la cabecera en borrador.
asiento.movimientos.extend(lineas)
sesion.flush()  # Guarda las líneas antes de confirmar el asiento.
asiento.estado = "confirmado"
sesion.commit()  # Verifica el cuadre y confirma todo junto.
```

Los dos `flush()` pertenecen a una sola transacción. No publican un asiento incompleto;
si la operación falla, debe revertirse. Confirmar la cabecera antes de insertar las líneas
activaría las protecciones que impiden modificar asientos ya confirmados.

## Verificación

```bash
uv run python -m utilidades.verificar_modelos
uv run alembic check
uv run pytest pruebas/integracion/prueba_modelos.py -q
```

`alembic check` compara los metadatos con la base y debe informar que no hay operaciones
nuevas de actualización. Se incluye comparación de valores por defecto del servidor.
La herramienta no garantiza por sí sola que triggers, funciones, cambios de ENUM o todas
las restricciones estén completos: esos cambios necesitan revisión manual y pruebas.

Las pruebas también cubren importes exactos, relaciones de pagos existentes y persistencia
JSON de auditoría y provisiones. Los ejemplos contables de las pruebas utilizan cuentas
sintéticas. El catálogo financiero y la certificación documentados para la demo se cargan
explícitamente con `utilidades.preparar_demostracion`, no al importar los modelos.

Fuentes: [mapeo declarativo de SQLAlchemy](https://docs.sqlalchemy.org/en/20/orm/declarative_tables.html),
[tipos PostgreSQL](https://docs.sqlalchemy.org/en/20/dialects/postgresql.html)
y [comparación de metadatos con Alembic](https://alembic.sqlalchemy.org/en/latest/autogenerate.html).
