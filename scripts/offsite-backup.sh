#!/usr/bin/env bash
# Copy the newest database backup off this machine, encrypted, into Cloudflare Workers KV.
#
#   scripts/offsite-backup.sh <backup-dir>            # upload the newest .dump, keep the newest 14 remotely
#   scripts/offsite-backup.sh --fetch <key> <out.dump> # download and decrypt one (for restore-db.sh)
#   scripts/offsite-backup.sh --list
#
# Encryption: GnuPG symmetric AES-256 with the passphrase in $PASSPHRASE_FILE (mode 600). Cloudflare
# only ever stores ciphertext. Keep a copy of that passphrase somewhere other than this machine
# (a password manager): without it the remote copies cannot be decrypted.
# Needs: KV_NAMESPACE_ID (Workers KV namespace), Wrangler signed in. Free tier: values up to 25 MiB.
set -euo pipefail
CONF_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/fieldops"
PASSPHRASE_FILE="${PASSPHRASE_FILE:-$CONF_DIR/backup.passphrase}"
KEEP="${OFFSITE_KEEP:-14}"
NS="${KV_NAMESPACE_ID:?set KV_NAMESPACE_ID}"
read -r -a WRANGLER <<<"${WRANGLER:-npx --yes wrangler@4}"
kv() { WRANGLER_HIDE_BANNER=true "${WRANGLER[@]}" kv "$@" --namespace-id "$NS" --remote </dev/null; }
[[ -s "$PASSPHRASE_FILE" ]] || { echo "Missing $PASSPHRASE_FILE" >&2; exit 1; }

list() { kv key list --prefix "fieldops/" | python3 -c 'import sys,json; [print(k["name"]) for k in json.load(sys.stdin)]' | sort; }

case "${1:-}" in
  --list) list; exit 0 ;;
  --fetch)
    KEY="${2:?key}" OUT="${3:?output file}"
    umask 077
    [[ -e "$OUT" ]] && { echo "Refusing to overwrite $OUT" >&2; exit 1; }
    kv key get "$KEY" >"$OUT.gpg"
    gpg --batch --quiet --pinentry-mode loopback --passphrase-file "$PASSPHRASE_FILE" -o "$OUT" -d "$OUT.gpg"
    rm -f "$OUT.gpg"
    pg_restore --list "$OUT" >/dev/null && echo "$OUT (decrypted, pg_restore can read it)"
    exit 0 ;;
esac

DIR="${1:?usage: $0 <backup-dir>}"
NEWEST="$(ls -1t "$DIR"/*.dump 2>/dev/null | head -1)"
[[ -n "$NEWEST" ]] || { echo "No .dump in $DIR" >&2; exit 1; }
(cd "$DIR" && sha256sum -c --quiet "$(basename "$NEWEST").sha256")
umask 077
TMP="$(mktemp -d)"; trap 'rm -rf "$TMP"' EXIT
gpg --batch --quiet --pinentry-mode loopback --passphrase-file "$PASSPHRASE_FILE" \
  --symmetric --cipher-algo AES256 -o "$TMP/b.gpg" "$NEWEST"
KEY="fieldops/$(basename "$NEWEST").gpg"
kv key put "$KEY" --path "$TMP/b.gpg" >/dev/null
echo "uploaded $KEY ($(stat -c %s "$TMP/b.gpg") bytes, encrypted)"

# Remote retention: keys sort by timestamp, so drop all but the newest $KEEP.
list | head -n "-$KEEP" | while read -r old; do kv key delete "$old" >/dev/null && echo "deleted $old"; done
