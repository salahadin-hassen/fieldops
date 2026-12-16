#!/usr/bin/env bash
# Backend for Playwright: a fresh, dedicated database (fieldops_e2e) on every run, then
# runserver on :8001. Only ever drops the e2e database, never the development one.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT/backend"
export POSTGRES_DB=fieldops_e2e
export THROTTLE_AUTH="${THROTTLE_AUTH:-1000/min}"   # many sign-ups/logins from one IP in a test run
export LOG_LEVEL="${LOG_LEVEL:-WARNING}"
PSQL_ARGS=(-h "${POSTGRES_HOST:-127.0.0.1}" -p "${POSTGRES_PORT:-5436}" -U "${POSTGRES_USER:-fieldops}")
dropdb "${PSQL_ARGS[@]}" --if-exists "$POSTGRES_DB"
createdb "${PSQL_ARGS[@]}" "$POSTGRES_DB"
.venv/bin/python manage.py migrate --noinput >/dev/null
exec .venv/bin/python manage.py runserver 127.0.0.1:8001 --noreload
