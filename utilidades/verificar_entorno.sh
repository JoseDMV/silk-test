#!/usr/bin/env bash
set -euo pipefail

RAIZ="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$RAIZ"
export PATH="$HOME/.local/bin:/opt/homebrew/bin:/opt/homebrew/opt/libpq/bin:$PATH"

printf '=== Entorno de la prueba ===\n'
git --version
uv --version
uv run --locked python --version
uv run --locked flask --version
uv run --locked pytest --version
uv run --locked ruff --version
uv run --locked alembic --version
psql --version

printf '\n=== Contenedores y Kubernetes local ===\n'
docker version --format 'Docker cliente: {{.Client.Version}} | servidor: {{.Server.Version}}'
docker compose version
kind version
kubectl version --client=true
docker image inspect postgres:17 --format 'PostgreSQL: {{index .RepoDigests 0}}'

printf '\n=== Diagramas ===\n'
if [[ "$(uname -s)" == Darwin ]]; then
    printf 'draw.io Desktop: '
    /usr/libexec/PlistBuddy -c 'Print :CFBundleShortVersionString' /Applications/draw.io.app/Contents/Info.plist
else
    drawio --version
fi

printf '\nEntorno disponible. Esta comprobación no crea recursos ni ejecuta pruebas funcionales.\n'
