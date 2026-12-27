"""Configuración compartida por migraciones y utilidades locales."""

import os
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy import URL, make_url

RAIZ = Path(__file__).resolve().parents[1]


def obtener_url() -> URL:
    load_dotenv(RAIZ / ".env", override=False)
    if os.getenv("DATABASE_URL"):
        return make_url(os.environ["DATABASE_URL"])
    return URL.create(
        "postgresql+psycopg",
        username=os.environ.get("POSTGRES_USER", "silk"),
        password=os.environ["POSTGRES_PASSWORD"],
        host=os.environ.get("POSTGRES_HOST", "127.0.0.1"),
        port=int(os.environ.get("POSTGRES_PORT", "55432")),
        database=os.environ.get("POSTGRES_DB", "creditos"),
    )
