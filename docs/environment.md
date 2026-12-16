# Environment variables

| Variable | Default | Production | Purpose |
|---|---|---|---|
| `DJANGO_ENV` | `development` | `production` | Turns on secure cookies, HSTS, SSL redirect and the secret-key requirement |
| `DJANGO_SECRET_KEY` | dev-only key | **required**, 50+ characters | Signing key. Production refuses to start without it, or with a placeholder (`change-me…`) |
| `DJANGO_DEBUG` | true unless production | false | Never true in production |
| `DJANGO_ALLOWED_HOSTS` | `localhost,127.0.0.1,testserver` | your domain | Comma-separated |
| `DJANGO_CSRF_TRUSTED_ORIGINS` | `http://localhost:5173` | `https://your.domain` | Needed only if the Origin differs from Host |
| `DJANGO_NUM_PROXIES` | `0` | number of proxies in front | Client IP for rate limiting |
| `DJANGO_SECURE_SSL_REDIRECT` | `true` in production | `true` | Set to `false` only for local plain-HTTP compose |
| `DJANGO_HSTS_SECONDS` | `31536000` | — | HSTS max-age |
| `DJANGO_ADMIN_URL` | `admin/` | a non-guessable path | Django admin mount point |
| `POSTGRES_DB` / `POSTGRES_USER` / `POSTGRES_PASSWORD` / `POSTGRES_HOST` / `POSTGRES_PORT` | `fieldops` / `fieldops` / empty / `127.0.0.1` / `5436` | your database | Connection |
| `POSTGRES_CONN_MAX_AGE` | `60` | — | Persistent connection lifetime (seconds) |
| `REDIS_URL` | unset | `redis://redis:6379/0` | Shared cache (rate limits apply across workers) and the default Celery broker. Without it, the cache is per process and tasks run eagerly |
| `CELERY_BROKER_URL` | `REDIS_URL`, else `memory://` | unset | Override the broker |
| `CELERY_TASK_ALWAYS_EAGER` | true when `REDIS_URL` is unset | false | Run tasks in-process (development and tests) |
| `APP_BASE_URL` | `http://127.0.0.1:5173` | `https://your.domain` | Base for links inside emails |
| `DEFAULT_FROM_EMAIL` | `FieldOps <no-reply@fieldops.invalid>` | your sender | From address |
| `DJANGO_CACHE` | locmem (per process) | `REDIS_URL` instead, or `database` without Redis | `database` keeps the cache in PostgreSQL (`manage.py createcachetable`), shared by all workers |
| `EMAIL_BACKEND` | `console` (development), `disabled` (production) | `disabled`, or `smtp` once a provider is approved | `console` prints emails to the log and is refused in production (invitation links are secrets); `disabled` discards them; a full dotted backend path also works |
| `EMAIL_HOST` / `EMAIL_PORT` / `EMAIL_HOST_USER` / `EMAIL_HOST_PASSWORD` / `EMAIL_USE_TLS` | `localhost` / `587` / empty / empty / true | your provider | SMTP settings, used only with `smtp` |
| `THROTTLE_ANON` / `THROTTLE_USER` / `THROTTLE_AUTH` | `60/min` / `600/min` / `10/min` | — | DRF rate limits. `AUTH` covers login and sign-up |
| `THROTTLE_INVITATION` / `THROTTLE_INVITATION_SEND` | `20/min` / `30/hour` | — | Invitation link lookups and accepts; sending invitations per owner |
| `LOGIN_FAILURES_PER_ACCOUNT` | `10` | — | Failed sign-ins per account in 15 minutes, across all IPs |
| `LOG_LEVEL` | `INFO` | `INFO` | Root log level |
| `LOG_FORMAT` | `json` | `json` | `plain` for readable local logs |
| `FIELDOPS_DB_PORT` | `5436` | — | Port used by `scripts/dev-db.sh` |
| `FIELDOPS_API_ORIGIN` | `http://127.0.0.1:8000` | — | Backend that the Vite dev server proxies to |
| `E2E_BASE_URL` | unset | — | Run Playwright against a deployed URL |
