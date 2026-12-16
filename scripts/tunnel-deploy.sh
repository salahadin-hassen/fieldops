#!/usr/bin/env bash
# Deploy (or update) FieldOps on THIS machine, published through a Cloudflare Tunnel.
# See docs/deployment.md, "Tunnel deployment". Safe to re-run: it never drops or recreates the
# live database, and it keeps the generated secrets.
#
#   scripts/tunnel-deploy.sh fieldops.example.com      # first run: also needs `cloudflared tunnel login`
#   PREPARE_ONLY=1 scripts/tunnel-deploy.sh …          # secrets, database, build and checks only
#
# Runs as four systemd --user services: fieldops-db (the PostgreSQL cluster from dev-db.sh),
# fieldops-api (gunicorn, production settings), fieldops-edge (Caddy), fieldops-tunnel (cloudflared).
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
DOMAIN="${1:?usage: $0 <hostname>}"
TUNNEL="${TUNNEL_NAME:-fieldops}"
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
set -a; . "$ENV_FILE"; set +a

echo "2. Database $DB (created if missing, never dropped)"
"$ROOT/scripts/dev-db.sh" status >/dev/null 2>&1 || "$ROOT/scripts/dev-db.sh" start >/dev/null
psql "${CONN[@]}" -d postgres -tAc "SELECT 1 FROM pg_database WHERE datname='$DB'" | grep -q 1 \
  || createdb "${CONN[@]}" "$DB"

echo "3. Build frontend, migrate, collectstatic, deploy checks"
(cd "$ROOT/frontend" && npm ci --silent && npm run -s build >/dev/null)
(cd "$ROOT/backend" && .venv/bin/python manage.py migrate --noinput >/dev/null \
  && .venv/bin/python manage.py collectstatic --noinput >/dev/null \
  && .venv/bin/python manage.py check --deploy --fail-level WARNING)

[[ "${PREPARE_ONLY:-0}" == 1 ]] && { echo "Prepared (PREPARE_ONLY=1): no tunnel or services touched."; exit 0; }

echo "4. Tunnel $TUNNEL -> $DOMAIN"
cloudflared tunnel info "$TUNNEL" >/dev/null 2>&1 || cloudflared tunnel create "$TUNNEL"
TUNNEL_ID="$(cloudflared tunnel info --output json "$TUNNEL" 2>/dev/null | python3 -c 'import sys,json; print(json.load(sys.stdin)["id"])')"
cat >"$CONF_DIR/cloudflared.yml" <<EOF
tunnel: $TUNNEL_ID
credentials-file: $HOME/.cloudflared/$TUNNEL_ID.json
no-autoupdate: true
ingress:
  - hostname: $DOMAIN
    service: http://127.0.0.1:$EDGE_PORT
  - service: http_status:404
EOF
cloudflared tunnel route dns "$TUNNEL" "$DOMAIN"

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
# One process with threads: without Redis the cache (rate limits, login guard) is per process.
# No --access-logfile: gunicorn would log query strings. Django logs the route template instead.
ExecStart=$ROOT/backend/.venv/bin/gunicorn config.wsgi:application --bind 127.0.0.1:$API_PORT --workers 1 --threads 8 --forwarded-allow-ips 127.0.0.1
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
ExecStart=$(command -v cloudflared) tunnel --config $CONF_DIR/cloudflared.yml run
Restart=always
RestartSec=5
[Install]
WantedBy=default.target
EOF
systemctl --user daemon-reload
systemctl --user enable --now fieldops-db fieldops-api fieldops-edge fieldops-tunnel >/dev/null
systemctl --user restart fieldops-api fieldops-edge fieldops-tunnel

for _ in $(seq 60); do curl -fs "http://127.0.0.1:$EDGE_PORT/readyz" >/dev/null 2>&1 && break; sleep 1; done
echo "Deployed. Verify with: scripts/verify-deployment.sh https://$DOMAIN"
