# Deployment

> **Status:** live at `https://fieldops.sahelyon.com` since 2026-12-16, using the **tunnel
> deployment** below, on the authoring machine. The single-VM Compose topology that follows is the
> intended production setup, but its Docker images, Compose files and Caddy-on-a-VM have **not**
> been run anywhere: there is no Docker on the authoring machine, and GitHub Actions has not run yet.

## Topology (single VM)

```
Internet ─▶ caddy :80/:443   TLS (Let's Encrypt, auto-renewed), HTTP→HTTPS redirect     [docker-compose.tls.yml]
             └─▶ web :8080   nginx: SPA, security headers, proxies /api /admin /static /healthz /readyz
                   └─▶ backend :8000   gunicorn (3 workers), Django
                         ├─▶ db       PostgreSQL 16 (volume pgdata: the only state worth backing up)
                         └─▶ redis    cache, throttle counters, Celery broker (no persistence)
                 worker, beat   Celery: notification delivery, sweeper, idempotency purge
                 migrate        one-shot `manage.py migrate` before backend and worker start
```

Why one VM with Compose: it runs the exact artefacts CI builds and smoke-tests, needs no
platform-specific configuration, and fits on a small instance. A managed platform (PaaS) can run
the same images, but each needs its own service definitions, and its own pricing to check.

## First deployment

1. A Linux VM with Docker and the Compose plugin (v2.24+, for `!reset`). Open ports 80 and 443
   only. Point a DNS `A`/`AAAA` record for your domain at it.
2. `cp .env.example .env`, then set real values. Production refuses to start with placeholders:
   - `DJANGO_SECRET_KEY`: `openssl rand -hex 32`
   - `POSTGRES_PASSWORD`: `openssl rand -hex 16`
   - `DJANGO_ALLOWED_HOSTS=your.domain`, `DJANGO_CSRF_TRUSTED_ORIGINS=https://your.domain`,
     `APP_BASE_URL=https://your.domain`
   - `DJANGO_ADMIN_URL`: a non-guessable path, for example `ops-$(openssl rand -hex 6)/`
   - `FIELDOPS_DOMAIN=your.domain`, `ACME_EMAIL=…` and `DJANGO_NUM_PROXIES=2` (Caddy + nginx)
   - Email: leave `EMAIL_BACKEND=disabled` until an email provider is approved; invitation links
     are then shared by hand (see ADR-0010). `console` is refused in production because it would
     print invitation links and customer addresses into the logs.

   `chmod 600 .env` and keep it out of Git.
3. `docker compose -f docker-compose.yml -f docker-compose.tls.yml up -d --build`
4. Verify (read-only checks: TLS, redirect, headers on page, assets and API, readiness, cookie
   flags, admin path): `scripts/verify-deployment.sh https://your.domain`
5. End to end against the real host. This creates test organizations whose emails end in
   `.invalid`: `cd frontend && E2E_BASE_URL=https://your.domain npx playwright test`
6. Optional, clearly labelled demo data:
   `docker compose run --rm backend python manage.py seed_demo --allow-production`

## Updating

`git pull && docker compose -f docker-compose.yml -f docker-compose.tls.yml up -d --build`.
`migrate` runs before the new backend starts. Migrations are forward-only. When one is not
additive, deploy code that works with both schemas first. Take a backup before any deploy that
includes migrations.

## Backups and restore

- **Take one:** `BACKUP_VIA=compose scripts/backup-db.sh /var/backups/fieldops` writes
  `fieldops-<UTC>.dump` (pg_dump custom format) and a `.sha256`. Files are mode 600: they contain
  customer personal data.
- **Schedule:** for example a nightly cron entry
  `15 2 * * * cd /srv/fieldops && BACKUP_VIA=compose scripts/backup-db.sh /var/backups/fieldops`.
  Copy the files off the VM (another region or provider), and delete old ones on a schedule you
  have decided on (for example 30 daily copies).
- **Restore:** `scripts/restore-db.sh <file>.dump fieldops_restored_<date>` restores into a **new**
  database and verifies the checksum first. It never drops or overwrites a database. Point
  `POSTGRES_DB` at the restored database and restart `backend`, `worker` and `beat` once you have
  checked it.
- **Drill:** `scripts/restore-drill.sh` backs up, restores into a scratch database, compares every
  table's row count, checks that the extensions, the audit trigger (still blocking `UPDATE`) and
  the exclusion constraints survived, confirms no migrations are pending, then drops only the
  scratch database. It was run on the development database on 2026-12-16: 34 tables, row counts
  equal. Run it against production after the first deployment and then regularly.

## Tunnel deployment (the live instance)

The live instance at `https://fieldops.sahelyon.com` does **not** use the VM topology above: no VM
was available, so the owner approved running it on the authoring machine behind Cloudflare (free).

```
Internet ─▶ Cloudflare: TLS, HTTP→HTTPS, Worker "fieldops-edge" on the custom domain
             └─▶ Workers VPC service "fieldops-edge" ─▶ Tunnel "fieldops" ─▶ cloudflared (this machine)
                   └─▶ Caddy 127.0.0.1:8180 ─▶ gunicorn 127.0.0.1:8100 ─▶ PostgreSQL 16 :5436 (db fieldops_live)
```

Why a Worker in front instead of a tunnel DNS record: the available Cloudflare credentials
(Wrangler's sign-in) may create tunnels, Workers VPC services and Worker custom domains, but not
DNS records. The Worker (`deploy/cloudflare/src/index.js`) only redirects HTTP to HTTPS, replaces
client-sent `X-Forwarded-*` headers with the address Cloudflare saw (checked live: a forged
`X-Forwarded-For` is discarded), and answers 503 when this machine is offline. Workers VPC is free on
all plans during its beta; the Worker runs on the Workers Free plan.

One-time Cloudflare setup (done on 2026-12-16):
1. A remotely-managed tunnel named `fieldops` (`config_src: cloudflare`); its token is stored in
   `~/.config/fieldops/tunnel.env` (mode 600, `TUNNEL_TOKEN=…`).
2. `wrangler vpc service create fieldops-edge --type http --tunnel-id <id> --ipv4 127.0.0.1 --http-port 8180`
3. `npx --yes wrangler@4 deploy --config deploy/cloudflare/wrangler.jsonc` (the service id is in that file).

Deploy and update: `scripts/tunnel-deploy.sh fieldops.sahelyon.com`. It generates the app secrets once
into `~/.config/fieldops/live.env` (mode 600), creates the `fieldops_live` database if missing (never
drops it), builds, migrates, runs `check --deploy`, and (re)starts four systemd user services:
`fieldops-db`, `fieldops-api`, `fieldops-edge` (Caddy), `fieldops-tunnel` (cloudflared). Logs:
`journalctl --user -u fieldops-api -u fieldops-edge -u fieldops-tunnel`.

`deploy/tunnel/Caddyfile` does nginx's job: the same security headers on every response, the same
cache rules and routing, and a JSON access log without query strings or headers. It listens on
loopback only, so nothing on this machine is reachable except through the tunnel.

Limits, compared with the VM topology:
- **Uptime is the machine's.** The site is down while this computer sleeps, reboots or is offline.
- **No Redis, no Celery worker or beat.** Tasks (notification delivery) run inline after the
  transaction commits. The cache (rate limits, login guard) is a PostgreSQL table
  (`DJANGO_CACHE=database`), so it is shared by the three gunicorn workers and survives restarts.
  Beat's two jobs run from systemd timers through `manage.py run_periodic`: the notification
  sweeper every minute, and the idempotency-key purge daily.
- **The database shares the development PostgreSQL cluster** (`.devdb/`, trust auth on loopback),
  in its own database. Anyone with a shell on this machine can read it.
- **Email is disabled.** Owners share invitation links shown in the app. Notifications are
  recorded as "Not sent (email off)", never as sent.
- **Backups** run nightly at 02:15 (`fieldops-backup.timer`) into `~/.local/share/fieldops/backups`
  (mode 700, files 600), keeping the newest 14. The newest dump is also copied off the machine
  every night: `scripts/offsite-backup.sh` encrypts it (GnuPG, AES-256, passphrase in
  `~/.config/fieldops/backup.passphrase`) and stores it in the Workers KV namespace
  `fieldops-backups`, keeping the newest 14. Restore from there with
  `scripts/offsite-backup.sh --fetch <key> <file>.dump`, then `scripts/restore-db.sh`. **Keep a copy
  of the passphrase off this machine** (a password manager): without it the remote copies are
  unreadable. The restore drill passed against `fieldops_live` on
  2026-12-16 (34 tables, 615 rows).
- **Verified live on 2026-12-16:** `verify-deployment.sh` passed every check, all 6 Playwright
  tests passed, and client addresses reach Django correctly (a forged `X-Forwarded-For` is dropped
  by the Worker).

### Demo organization

"Northwind Climate Services (Demo)" was created on the live instance with `manage.py seed_demo
--allow-production`. It has four users, one per role (owner, dispatcher, two technicians), at
`@demo.fieldops.invalid` addresses that cannot receive mail. They share one password, which is kept
in `~/.config/fieldops/demo.env` and is not in this repository. Everything in it is labelled as
demo data.

## Local rehearsal (no Docker needed)

`scripts/prod-rehearsal.sh` runs the production configuration locally and checks it:
- the minified frontend build;
- a new scratch database;
- gunicorn with `DJANGO_ENV=production`, a random secret key and a random admin path;
- `scripts/rehearsal/edge.py`, a stand-in for the nginx container that applies the real
  `frontend/security-headers.conf` and the same routing.

It then runs `verify-deployment.sh --local`, checks that the verifier *fails* against gunicorn
alone, runs the whole Playwright suite, and checks that no query strings reached the server
logs. Last run, 2026-12-16: all checks and 6 of 6 end-to-end tests passed.

What it does **not** prove: nginx itself (the config was only parsed with `crossplane`), Caddy,
TLS, the Docker images, Redis or the Celery worker against a real broker.

## Operations

- **Logs:** JSON on stdout. Read them with `docker compose logs backend web worker`. Requests
  carry `request_id`, which nginx and Django share, plus the route template, status and duration.
  No log line contains a query string: gunicorn's access log is off, and nginx and Caddy log the
  path only.
- **Health:** `/healthz` (process) and `/readyz` (database and migrations).
- **Secrets:** environment only. Rotating `DJANGO_SECRET_KEY` logs everyone out.
- **HSTS preload:** deliberately off. Enable `SECURE_HSTS_PRELOAD` only when the whole domain will
  stay HTTPS-only for good.
