# Deployment

> **Status:** the Compose stack below has **not** been run on the authoring machine, which has no
> Docker. The CI job `compose` builds it and smoke-tests it through nginx. Until that job has passed
> on GitHub, treat this guide as unverified. Nothing has been deployed to any host.

## Topology

```
Internet ─TLS─▶ host proxy / load balancer (sets X-Forwarded-Proto)
                 └─▶ web (nginx :8080): SPA + CSP headers, proxies /api, /admin, /healthz, /readyz
                       └─▶ backend (gunicorn, 3 workers :8000) ─▶ db (PostgreSQL 16), redis (cache)
                 migrate: one-shot `manage.py migrate` before the backend starts
```

## Steps (single VM)

1. Install Docker and the Compose plugin. Point DNS at the VM and terminate TLS in front of
   port 8080, for example with Caddy or a cloud load balancer.
2. `cp .env.example .env` and fill in real values: a long random `DJANGO_SECRET_KEY`, a strong
   `POSTGRES_PASSWORD`, your domain in `DJANGO_ALLOWED_HOSTS` and `DJANGO_CSRF_TRUSTED_ORIGINS`,
   and a non-guessable `DJANGO_ADMIN_URL`. Keep `.env` out of Git.
3. `docker compose up -d --build`. The `migrate` service applies migrations before `backend` starts.
4. Verify: `curl https://your.domain/readyz` should return `{"status": "ok", "database": "ok"}`.
5. Run the end-to-end suite against it:
   `cd frontend && E2E_BASE_URL=https://your.domain npx playwright test`.
6. Optional demo organization: `docker compose run --rm backend python manage.py seed_demo --allow-production`.

## Operations

- **Logs:** JSON on stdout (`docker compose logs backend`). Each line includes `request_id`, the
  route template, status, duration, user ID and org ID. Responses echo `X-Request-ID`.
- **Health:** `/healthz` (process) and `/readyz` (database and migrations). Wire both into your
  load balancer.
- **Backups:** the database is the only stateful service. Schedule `pg_dump` (or use a managed
  Postgres) and test a restore. Redis holds only cache data.
- **Migrations:** always forward-only in production. Deploy code that works with both the old and
  new schema when a migration is not additive.
- **Secrets:** environment only. Rotate `DJANGO_SECRET_KEY` by deploying a new value; this logs everyone out.
- **HSTS preload:** this is deliberately off. Enable `SECURE_HSTS_PRELOAD` only once you are sure
  the whole domain will be HTTPS-only for good.
