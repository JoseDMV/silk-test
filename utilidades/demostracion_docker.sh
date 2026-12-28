#!/usr/bin/env bash
set -euo pipefail

RAIZ="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$RAIZ"
export API_PORT="${API_PORT_DEMO:-8082}"
export POSTGRES_PORT="${POSTGRES_PORT_DEMO:-55434}"
printf 'Demo local: fecha 2026-12-28; API http://127.0.0.1:%s; proyecto silk-demo.\n' "$API_PORT" >&2
exec docker compose --project-name silk-demo \
    --file compose.yaml --file compose.demo.yaml "$@"
