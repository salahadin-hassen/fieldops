#!/usr/bin/env bash
# User-owned PostgreSQL 16 cluster for local development and tests.
# Lives in .devdb/ (git-ignored), listens on 127.0.0.1:${FIELDOPS_DB_PORT:-5436}
# with trust auth for local connections only. No root or Docker needed.
# Usage: scripts/dev-db.sh init|start|stop|status|psql
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
PORT="${FIELDOPS_DB_PORT:-5436}"
DATA="$ROOT/.devdb/data"
PGBIN="${PGBIN:-$(pg_config --bindir 2>/dev/null || true)}"
[[ -x "$PGBIN/pg_ctl" ]] || PGBIN="$(ls -d /usr/lib/postgresql/*/bin 2>/dev/null | sort -V | tail -1)"
[[ -x "$PGBIN/pg_ctl" ]] || { echo "PostgreSQL server binaries not found; set PGBIN" >&2; exit 1; }

start() {
  "$PGBIN/pg_ctl" -D "$DATA" -l "$ROOT/.devdb/postgres.log" \
    -o "-p $PORT -k $ROOT/.devdb -c listen_addresses=127.0.0.1" -w start
}

case "${1:-}" in
  init)
    if [[ ! -d "$DATA" ]]; then
      mkdir -p "$ROOT/.devdb"
      "$PGBIN/initdb" -D "$DATA" -U fieldops --auth=trust -E UTF8 >/dev/null
    fi
    "$PGBIN/pg_ctl" -D "$DATA" status >/dev/null 2>&1 || start
    "$PGBIN/psql" -h 127.0.0.1 -p "$PORT" -U fieldops -d postgres -tAc \
      "SELECT 1 FROM pg_database WHERE datname='fieldops'" | grep -q 1 \
      || "$PGBIN/createdb" -h 127.0.0.1 -p "$PORT" -U fieldops fieldops
    echo "PostgreSQL ready: postgres://fieldops@127.0.0.1:$PORT/fieldops"
    ;;
  start) start ;;
  stop) "$PGBIN/pg_ctl" -D "$DATA" -w stop ;;
  status) "$PGBIN/pg_ctl" -D "$DATA" status ;;
  psql) exec "$PGBIN/psql" -h 127.0.0.1 -p "$PORT" -U fieldops fieldops ;;
  *) echo "usage: $0 init|start|stop|status|psql" >&2; exit 2 ;;
esac
