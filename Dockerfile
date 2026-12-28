# syntax=docker/dockerfile:1.7
FROM python:3.13.18-slim-bookworm@sha256:e7eb637a371cde6969075753238611dfda78dc9eeea4b5790708ebf4f1addee7 AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/app/.venv/bin:$PATH" \
    UV_PYTHON_DOWNLOADS=never \
    UV_LINK_MODE=copy
WORKDIR /app
RUN groupadd --gid 10001 aplicacion \
    && useradd --uid 10001 --gid 10001 --no-create-home --no-log-init aplicacion
ADD --checksum=sha256:90a6f1a7978a1b1b096dca6c57511ca48d3b8cf052f8e704baf358f34ea2f21b \
    --chmod=0644 https://truststore.pki.rds.amazonaws.com/global/global-bundle.pem \
    /etc/ssl/certs/rds-global-bundle.pem

FROM base AS dependencias
COPY --from=ghcr.io/astral-sh/uv:0.13.17@sha256:8378047194bd6f361220fb1a9af9cebb3f348ae967f2c7d5997d47fc3dd64fe9 /uv /usr/local/bin/uv
COPY pyproject.toml uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-dev --no-install-project

FROM base AS fuentes
COPY pyproject.toml uv.lock alembic.ini wsgi.py ./
COPY aplicacion/ ./aplicacion/
COPY utilidades/ ./utilidades/
COPY migraciones/ ./migraciones/
COPY base_datos/ ./base_datos/
COPY datos_iniciales/ ./datos_iniciales/
COPY ejemplos/ ./ejemplos/
COPY ejercicio5/consultas/ ./ejercicio5/consultas/

FROM fuentes AS pruebas
COPY --from=dependencias /usr/local/bin/uv /usr/local/bin/uv
COPY --from=dependencias /app/.venv /app/.venv
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-install-project
COPY pruebas/ ./pruebas/
USER 10001:10001
CMD ["pytest", "-q", "-p", "no:cacheprovider"]

FROM fuentes AS ejecucion
COPY --from=dependencias /app/.venv /app/.venv
USER 10001:10001
EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=5s --start-period=15s --retries=3 \
    CMD ["python", "-c", "from urllib.request import urlopen; urlopen('http://127.0.0.1:8000/api/v1/disponibilidad', timeout=3)"]
CMD ["gunicorn", "--bind", "0.0.0.0:8000", "--no-control-socket", "--workers", "2", "--threads", "2", "--worker-tmp-dir", "/dev/shm", "--timeout", "30", "--graceful-timeout", "30", "wsgi:aplicacion"]
