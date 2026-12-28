#!/usr/bin/env bash
set -euo pipefail

RAIZ="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$RAIZ"

if [[ -f .env ]]; then
    printf 'Se conserva el archivo .env existente.\n'
    exit 0
fi

command -v openssl >/dev/null || { printf 'Se requiere openssl para generar la contraseña local.\n' >&2; exit 1; }
CLAVE_POSTGRES="$(openssl rand -hex 32)"
umask 077
set -o noclobber
cat > .env <<EOF
POSTGRES_DB=creditos
POSTGRES_USER=silk
POSTGRES_PASSWORD=${CLAVE_POSTGRES}
POSTGRES_HOST=127.0.0.1
POSTGRES_PORT=55432
API_PORT=8080
LIMITE_ENDEUDAMIENTO=0.35
MODO_DEMOSTRACION=false
FECHA_DEMOSTRACION=
EOF
printf 'Se creó .env con una contraseña aleatoria. El archivo está excluido de Git.\n'
