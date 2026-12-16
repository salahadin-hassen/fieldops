#!/usr/bin/env bash
# Restore a backup into a NEW database. It never drops or overwrites an existing database:
# point the app at the restored database (POSTGRES_DB) once you have checked it.
#
#   scripts/restore-db.sh backups/fieldops-20261216T070000Z.dump fieldops_restored
set -euo pipefail
FILE="${1:?usage: restore-db.sh <backup.dump> <new-database-name>}"
TARGET="${2:?usage: restore-db.sh <backup.dump> <new-database-name>}"
[[ "$TARGET" =~ ^[a-z_][a-z0-9_]{0,62}$ ]] || { echo "Database name must be lowercase letters, digits, _" >&2; exit 1; }
if [[ -f "$FILE.sha256" ]]; then
  (cd "$(dirname "$FILE")" && sha256sum --quiet -c "$(basename "$FILE").sha256")
fi
export PGPASSWORD="${POSTGRES_PASSWORD:-}"
CONN=(-h "${POSTGRES_HOST:-127.0.0.1}" -p "${POSTGRES_PORT:-5436}" -U "${POSTGRES_USER:-fieldops}")
exists="$(psql "${CONN[@]}" -d postgres -tAc "select 1 from pg_database where datname = '$TARGET'")"
[[ -z "$exists" ]] || { echo "Database $TARGET already exists; choose a new name." >&2; exit 1; }
createdb "${CONN[@]}" "$TARGET"
pg_restore "${CONN[@]}" --no-owner --no-privileges --exit-on-error -d "$TARGET" "$FILE"
echo "Restored into $TARGET"
