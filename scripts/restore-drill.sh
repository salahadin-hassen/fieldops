#!/usr/bin/env bash
# Prove a backup can be restored: back up the source database, restore it into a scratch
# database, compare every table's row count, check the schema-level guarantees came back
# (extensions, the audit trigger, exclusion constraints) and that Django sees no pending
# migrations. The scratch database is the only thing this script drops, and only if it created it.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
SRC="${POSTGRES_DB:-fieldops}"
DRILL="${SRC}_restore_drill_$(date -u +%Y%m%d%H%M%S)"
WORK="$(mktemp -d)"
export PGPASSWORD="${POSTGRES_PASSWORD:-}"
CONN=(-h "${POSTGRES_HOST:-127.0.0.1}" -p "${POSTGRES_PORT:-5436}" -U "${POSTGRES_USER:-fieldops}")
created=0
cleanup() { [[ $created == 1 ]] && dropdb "${CONN[@]}" --if-exists "$DRILL"; rm -rf "$WORK"; }
trap cleanup EXIT

counts() {
  psql "${CONN[@]}" -d "$1" -tA -F' ' -c "select table_name from information_schema.tables
    where table_schema = 'public' and table_type = 'BASE TABLE' order by 1" |
  while read -r t; do echo "$t $(psql "${CONN[@]}" -d "$1" -tAc "select count(*) from \"$t\"")"; done
}

DUMP="$(POSTGRES_DB="$SRC" "$ROOT/scripts/backup-db.sh" "$WORK")"
echo "1. Backed up $SRC: $(du -h "$DUMP" | cut -f1)"
"$ROOT/scripts/restore-db.sh" "$DUMP" "$DRILL" >/dev/null
created=1
echo "2. Restored into $DRILL"

counts "$SRC" >"$WORK/src.txt"
counts "$DRILL" >"$WORK/dst.txt"
diff -u "$WORK/src.txt" "$WORK/dst.txt" >/dev/null || { echo "Row counts differ:"; diff -u "$WORK/src.txt" "$WORK/dst.txt"; exit 1; }
echo "3. Row counts match for $(wc -l <"$WORK/src.txt") tables ($(awk '{s+=$2} END {print s}' "$WORK/src.txt") rows)"

q() { psql "${CONN[@]}" -d "$DRILL" -tAc "$1"; }
[[ "$(q "select count(*) from pg_extension where extname in ('btree_gist','pg_trgm')")" == 2 ]] || { echo "extensions missing"; exit 1; }
[[ "$(q "select count(*) from pg_trigger where tgrelid = 'audit_auditevent'::regclass and not tgisinternal")" -ge 1 ]] || { echo "audit trigger missing"; exit 1; }
[[ "$(q "select count(*) from pg_constraint where contype = 'x'")" -ge 2 ]] || { echo "exclusion constraints missing"; exit 1; }
if [[ "$(q "select count(*) from audit_auditevent")" -gt 0 ]]; then
  if q "update audit_auditevent set action = action" >/dev/null 2>&1; then echo "audit log is writable after restore"; exit 1; fi
fi
echo "4. Extensions, audit trigger (still blocks UPDATE) and exclusion constraints restored"

if ! (cd "$ROOT/backend" && POSTGRES_DB="$DRILL" .venv/bin/python manage.py migrate --check >/dev/null 2>&1); then
  echo "The restored database has unapplied migrations. If $SRC has them too, the backup is faithful"
  echo "and $SRC itself needs 'manage.py migrate'; otherwise the restore lost schema state."
  exit 1
fi
echo "5. Django: no unapplied migrations on the restored database"
echo "Restore drill passed for $SRC."
