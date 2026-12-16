#!/usr/bin/env bash
# Take a compressed, restorable backup of the FieldOps database.
#
#   scripts/backup-db.sh [output-dir]            # uses POSTGRES_* from the environment
#   BACKUP_VIA=compose scripts/backup-db.sh      # runs pg_dump inside the Compose "db" service
#
# Writes <dir>/fieldops-<UTC timestamp>.dump (pg_dump custom format) and a .sha256 next to it.
# Backups contain customer personal data: they are created mode 600, and the directory 700.
# Never overwrites an existing file.
set -euo pipefail
OUT_DIR="${1:-backups}"
DB="${POSTGRES_DB:-fieldops}"
STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
FILE="$OUT_DIR/$DB-$STAMP.dump"

umask 077
mkdir -p "$OUT_DIR"
[[ -e "$FILE" ]] && { echo "Refusing to overwrite $FILE" >&2; exit 1; }

if [[ "${BACKUP_VIA:-}" == "compose" ]]; then
  docker compose exec -T db sh -c 'pg_dump -Fc --no-owner --no-privileges -U "$POSTGRES_USER" "$POSTGRES_DB"' >"$FILE.partial"
else
  PGPASSWORD="${POSTGRES_PASSWORD:-}" pg_dump -Fc --no-owner --no-privileges \
    -h "${POSTGRES_HOST:-127.0.0.1}" -p "${POSTGRES_PORT:-5436}" -U "${POSTGRES_USER:-fieldops}" "$DB" >"$FILE.partial"
fi
# Only a complete dump gets the real name, so a failed run never looks like a good backup.
if [[ "${BACKUP_VIA:-}" == "compose" ]]; then
  docker compose exec -T db pg_restore --list <"$FILE.partial" >/dev/null   # same version as the server
else
  pg_restore --list "$FILE.partial" >/dev/null
fi
mv "$FILE.partial" "$FILE"
(cd "$OUT_DIR" && sha256sum "$(basename "$FILE")" >"$(basename "$FILE").sha256")
echo "$FILE"
