# Gestión de créditos de consumo

Implementación de la prueba técnica de Desarrollador Full Stack IA: PostgreSQL, Flask, SQLAlchemy, cálculos financieros y registro contable de partida doble.

## Preparación del entorno

Para verificar las herramientas y tomar la captura inicial:

```bash
bash utilidades/verificar_entorno.sh
```

Requisitos: uv, Docker con Compose, kind, kubectl y draw.io Desktop.

```bash
uv sync --locked
uv run python --version
uv run flask --version
uv run pytest --version
uv run ruff --version
```

`pyproject.toml` declara las dependencias. `uv.lock` fija las versiones resueltas. El entorno `.venv` se crea localmente y se excluye de Git.

PostgreSQL se ejecutará con la imagen oficial de la versión 17. No se requiere un servidor PostgreSQL instalado en la Mac.

## Recorrido

1. Modelo de datos PostgreSQL, restricciones, índices y diagrama ER en draw.io.
2. API Flask con Application Factory, Blueprints, migraciones Alembic y pruebas.
3. Arquitectura AWS teórica y fragmentos de infraestructura como código.
4. Ejercicios financieros y contables con procedimientos reproducibles.
5. Consultas de diagnóstico, corrección de datos y conciliación con auditoría.
6. Demo local con imágenes Docker y despliegue en kind.

Los nombres internos y la documentación se escriben en español. Se conservan las rutas, nombres y requisitos de idioma definidos expresamente en el enunciado, incluidos los mensajes de error de la API en inglés.

La arquitectura AWS será un diseño de producción; la demo se ejecutará localmente. Las capturas del proceso se guardan en `documentacion/evidencias/`.

## Estado

Preparación del entorno. El modelo de datos, la API y las pruebas funcionales se desarrollarán en las etapas siguientes.
