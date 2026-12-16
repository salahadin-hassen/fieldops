#!/usr/bin/env bash
# Run the production configuration locally without Docker, then check it:
#   - builds the frontend, collects static files
#   - creates a NEW scratch database (fieldops_rehearsal_<timestamp>) and migrates it
#   - starts gunicorn with DJANGO_ENV=production and a random secret key
#   - starts scripts/rehearsal/edge.py, a stand-in for the nginx container
#   - runs scripts/verify-deployment.sh --local and, unless SKIP_E2E=1, the Playwright suite
# Everything it started is stopped, and only the scratch database it created is dropped.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
EDGE_PORT="${EDGE_PORT:-8090}"
API_PORT="${API_PORT:-8002}"
DB="fieldops_rehearsal_$(date -u +%Y%m%d%H%M%S)"
CONN=(-h 127.0.0.1 -p "${POSTGRES_PORT:-5436}" -U "${POSTGRES_USER:-fieldops}")
LOGS="$(mktemp -d)"
pids=()
created=0
cleanup() {
  for pid in "${pids[@]}"; do kill "$pid" 2>/dev/null || true; done
  wait 2>/dev/null || true
  [[ $created == 1 ]] && dropdb "${CONN[@]}" --if-exists "$DB"
  echo "Logs kept in $LOGS"
}
trap cleanup EXIT

export DJANGO_ENV=production
export DJANGO_SECRET_KEY="$(openssl rand -hex 32)"
export DJANGO_ALLOWED_HOSTS=localhost
export DJANGO_CSRF_TRUSTED_ORIGINS="http://localhost:$EDGE_PORT"
export DJANGO_SECURE_SSL_REDIRECT=false   # no TLS locally; the verify script skips TLS checks too
export DJANGO_NUM_PROXIES=1
export DJANGO_ADMIN_URL="ops-$(openssl rand -hex 6)/"
export POSTGRES_DB="$DB" POSTGRES_PORT="${POSTGRES_PORT:-5436}"
export POSTGRES_PASSWORD="${POSTGRES_PASSWORD:-rehearsal-only-password}"  # trust auth locally; satisfies the guard
export THROTTLE_AUTH=1000/min LOGIN_FAILURES_PER_ACCOUNT=1000 THROTTLE_ANON=1000/min  # e2e signs up many users
export APP_BASE_URL="http://localhost:$EDGE_PORT"

echo "1. Build frontend"
(cd "$ROOT/frontend" && npm run -s build >"$LOGS/build.log")
echo "2. Scratch database $DB, migrate, collectstatic"
createdb "${CONN[@]}" "$DB"; created=1
(cd "$ROOT/backend" && .venv/bin/python manage.py migrate --noinput >"$LOGS/migrate.log" 2>&1 \
  && .venv/bin/python manage.py collectstatic --noinput >"$LOGS/static.log" 2>&1 \
  && .venv/bin/python manage.py check --deploy --fail-level ERROR >"$LOGS/check.log" 2>&1)  # W008 (no SSL redirect) is expected here
echo "3. gunicorn (production settings) on :$API_PORT, edge on :$EDGE_PORT"
(cd "$ROOT/backend" && exec .venv/bin/gunicorn config.wsgi:application --bind "127.0.0.1:$API_PORT" --workers 3 \
  --forwarded-allow-ips '*' >"$LOGS/gunicorn.log" 2>&1) & pids+=($!)
python3 "$ROOT/scripts/rehearsal/edge.py" "$EDGE_PORT" "$API_PORT" >"$LOGS/edge.log" 2>&1 & pids+=($!)
for _ in $(seq 60); do curl -fs "http://localhost:$EDGE_PORT/readyz" >/dev/null 2>&1 && break; sleep 0.5; done

echo "4. Verify"
"$ROOT/scripts/verify-deployment.sh" --local "http://localhost:$EDGE_PORT"
# Self-test: the verifier must reject a server without the edge's headers (gunicorn directly).
if "$ROOT/scripts/verify-deployment.sh" --local "http://localhost:$API_PORT" >"$LOGS/negative.log" 2>&1; then
  echo "verify-deployment.sh passed a server without security headers"; exit 1
fi
echo "   (and it fails, as it should, against gunicorn without the edge: $(grep -c FAIL "$LOGS/negative.log") failures)"
if [[ "${SKIP_E2E:-0}" != 1 ]]; then
  echo "5. Playwright against the rehearsal"
  (cd "$ROOT/frontend" && E2E_BASE_URL="http://localhost:$EDGE_PORT" npx playwright test --reporter=line)
fi
if grep -qE '[?&](search|q|email)=' "$LOGS"/gunicorn.log "$LOGS"/edge.log 2>/dev/null; then
  echo "Query strings found in server logs"; exit 1
fi
echo "Rehearsal passed."
