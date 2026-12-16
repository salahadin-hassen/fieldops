#!/usr/bin/env bash
# Deploy (or update) FieldOps on THIS machine, published through a Cloudflare Tunnel.
# See docs/deployment.md, "Tunnel deployment". Safe to re-run: it never drops or recreates the
# live database, and it keeps the generated secrets.
#
#   scripts/tunnel-deploy.sh fieldops.example.com      # needs the one-time Cloudflare setup first
#   PREPARE_ONLY=1 scripts/tunnel-deploy.sh …          # secrets, database, build and checks only
#
# Runs as four systemd --user services: fieldops-db (the PostgreSQL cluster from dev-db.sh),
# fieldops-api (gunicorn, production settings), fieldops-edge (Caddy), fieldops-tunnel (cloudflared),
# plus timers: nightly backup (newest 14 kept), the notification sweeper (every minute) and the
# idempotency-key purge (daily), which Celery beat runs where there is a broker.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
DOMAIN="${1:?usage: $0 <hostname>}"
CONF_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/fieldops"
ENV_FILE="$CONF_DIR/live.env"
UNITS="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"
API_PORT=8100 EDGE_PORT=8180
DB=fieldops_live
CONN=(-h 127.0.0.1 -p "${POSTGRES_PORT:-5436}" -U fieldops)

umask 077
mkdir -p "$CONF_DIR" "$UNITS"

echo "1. Secrets ($ENV_FILE, mode 600; generated once, kept on re-runs)"
if [[ ! -f "$ENV_FILE" ]]; then
  cat >"$ENV_FILE" <<EOF
DJANGO_ENV=production
DJANGO_SECRET_KEY=$(openssl rand -hex 32)
DJANGO_ALLOWED_HOSTS=$DOMAIN
DJANGO_CSRF_TRUSTED_ORIGINS=https://$DOMAIN
DJANGO_ADMIN_URL=ops-$(openssl rand -hex 8)/
# Cloudflare and Caddy both add an X-Forwarded-For hop.
DJANGO_NUM_PROXIES=2
APP_BASE_URL=https://$DOMAIN
EMAIL_BACKEND=disabled
POSTGRES_HOST=127.0.0.1
POSTGRES_PORT=${POSTGRES_PORT:-5436}
POSTGRES_DB=$DB
POSTGRES_USER=fieldops
# The cluster uses trust auth on loopback; this only satisfies the production guard.
POSTGRES_PASSWORD=$(openssl rand -hex 16)
API_PORT=$API_PORT
EDGE_PORT=$EDGE_PORT
DIST_DIR=$ROOT/frontend/dist
EOF
  echo "ADMIN_PATH=/$(grep '^DJANGO_ADMIN_URL=' "$ENV_FILE" | cut -d= -f2)" >>"$ENV_FILE"
fi
chmod 600 "$ENV_FILE"
# No Redis here: share the cache (rate limits, login guard) across processes through PostgreSQL.
grep -q "^DJANGO_CACHE=" "$ENV_FILE" || echo "DJANGO_CACHE=database" >>"$ENV_FILE"
set -a; . "$ENV_FILE"; set +a

echo "2. Database $DB (created if missing, never dropped)"
"$ROOT/scripts/dev-db.sh" status >/dev/null 2>&1 || "$ROOT/scripts/dev-db.sh" start >/dev/null
psql "${CONN[@]}" -d postgres -tAc "SELECT 1 FROM pg_database WHERE datname='$DB'" | grep -q 1 \
  || createdb "${CONN[@]}" "$DB"

echo "3. Build frontend, migrate, collectstatic, deploy checks"
(cd "$ROOT/frontend" && npm ci --silent && npm run -s build >/dev/null)
(cd "$ROOT/backend" && .venv/bin/python manage.py migrate --noinput >/dev/null \
  && .venv/bin/python manage.py createcachetable \
  && .venv/bin/python manage.py collectstatic --noinput >/dev/null \
  && .venv/bin/python manage.py check --deploy --fail-level WARNING)

[[ "${PREPARE_ONLY:-0}" == 1 ]] && { echo "Prepared (PREPARE_ONLY=1): no tunnel or services touched."; exit 0; }

echo "4. Tunnel (token in $CONF_DIR/tunnel.env)"
# One-time setup, described in docs/deployment.md: a remotely-managed tunnel, a Workers VPC
# service pointing at 127.0.0.1:$EDGE_PORT through it, and the Worker in deploy/cloudflare on the
# custom domain. Only the tunnel token is needed here.
[[ -f "$CONF_DIR/tunnel.env" ]] || { echo "Missing $CONF_DIR/tunnel.env (TUNNEL_TOKEN=...): see docs/deployment.md" >&2; exit 1; }
chmod 600 "$CONF_DIR/tunnel.env"

echo "5. systemd --user services"
unit() { cat >"$UNITS/$1.service"; }
unit fieldops-db <<EOF
[Unit]
Description=FieldOps PostgreSQL cluster
[Service]
Type=oneshot
RemainAfterExit=yes
ExecStart=/bin/bash -c '$ROOT/scripts/dev-db.sh status >/dev/null 2>&1 || $ROOT/scripts/dev-db.sh start'
[Install]
WantedBy=default.target
EOF
unit fieldops-api <<EOF
[Unit]
Description=FieldOps API (gunicorn, production settings)
Requires=fieldops-db.service
After=fieldops-db.service
[Service]
EnvironmentFile=$ENV_FILE
WorkingDirectory=$ROOT/backend
# The cache lives in PostgreSQL (DJANGO_CACHE=database), so several workers share rate limits.
# No --access-logfile: gunicorn would log query strings. Django logs the route template instead.
ExecStart=$ROOT/backend/.venv/bin/gunicorn config.wsgi:application --bind 127.0.0.1:$API_PORT --workers 3 --threads 2 --forwarded-allow-ips 127.0.0.1
Restart=always
RestartSec=3
[Install]
WantedBy=default.target
EOF
unit fieldops-edge <<EOF
[Unit]
Description=FieldOps edge (Caddy: SPA, security headers, API proxy)
After=fieldops-api.service
[Service]
EnvironmentFile=$ENV_FILE
ExecStart=$(command -v caddy) run --config $ROOT/deploy/tunnel/Caddyfile --adapter caddyfile
Restart=always
RestartSec=3
[Install]
WantedBy=default.target
EOF
unit fieldops-tunnel <<EOF
[Unit]
Description=FieldOps Cloudflare Tunnel
After=fieldops-edge.service network-online.target
[Service]
# cloudflared reads TUNNEL_TOKEN from the environment, so the token is not on the command line.
EnvironmentFile=$CONF_DIR/tunnel.env
ExecStart=$(command -v cloudflared) tunnel --no-autoupdate run
Restart=always
RestartSec=5
[Install]
WantedBy=default.target
EOF
BACKUPS="${XDG_DATA_HOME:-$HOME/.local/share}/fieldops/backups"
unit fieldops-backup <<EOF
[Unit]
Description=FieldOps nightly database backup (keeps the newest 14)
Requires=fieldops-db.service
After=fieldops-db.service
[Service]
Type=oneshot
EnvironmentFile=$ENV_FILE
ExecStart=$ROOT/scripts/backup-db.sh $BACKUPS
# Retention: keep the 14 newest dumps (and their checksums); older ones are deleted.
ExecStartPost=/bin/bash -c 'ls -1t $BACKUPS/*.dump 2>/dev/null | tail -n +15 | while read -r f; do rm -f -- "\$\$f" "\$\$f.sha256"; done'
# Off-site: the newest dump, encrypted, to Workers KV (scripts/offsite-backup.sh; KV_NAMESPACE_ID in the env file).
ExecStartPost=$ROOT/scripts/offsite-backup.sh $BACKUPS
EOF
cat >"$UNITS/fieldops-backup.timer" <<EOF
[Unit]
Description=Nightly FieldOps database backup
[Timer]
OnCalendar=*-*-* 02:15:00
Persistent=true
[Install]
WantedBy=timers.target
EOF
# Celery beat's jobs, without a broker: systemd timers run them through run_periodic.
job() {  # job <unit> <task> <OnCalendar or OnUnitActiveSec line>
  cat >"$UNITS/$1.service" <<EOF
[Unit]
Description=FieldOps periodic job $2
Requires=fieldops-db.service
After=fieldops-db.service
[Service]
Type=oneshot
EnvironmentFile=$ENV_FILE
WorkingDirectory=$ROOT/backend
ExecStart=$ROOT/backend/.venv/bin/python manage.py run_periodic $2
EOF
  cat >"$UNITS/$1.timer" <<EOF
[Unit]
Description=FieldOps periodic job $2
[Timer]
$3
Persistent=true
[Install]
WantedBy=timers.target
EOF
}
job fieldops-sweep notifications.sweep "OnBootSec=2min
OnUnitActiveSec=1min"
job fieldops-purge core.purge_idempotency_records "OnCalendar=*-*-* 03:30:00"
systemctl --user daemon-reload
systemctl --user enable --now fieldops-db fieldops-api fieldops-edge fieldops-tunnel fieldops-backup.timer fieldops-sweep.timer fieldops-purge.timer >/dev/null
systemctl --user restart fieldops-api fieldops-edge fieldops-tunnel

for _ in $(seq 60); do curl -fs -H "Host: $DOMAIN" -H "X-Forwarded-Proto: https" "http://127.0.0.1:$EDGE_PORT/readyz" >/dev/null 2>&1 && break; sleep 1; done
echo "Origin up. Deploy the Worker if it changed: npx --yes wrangler@4 deploy --config deploy/cloudflare/wrangler.jsonc"
echo "Verify with: scripts/verify-deployment.sh https://$DOMAIN"
