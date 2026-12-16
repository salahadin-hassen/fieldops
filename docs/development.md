# Local development

The steps below need no Docker and no root access. They were verified on Ubuntu 24.04 with
Python 3.12, Node 24 and PostgreSQL 16 server binaries.

```bash
# 1. Database: a user-owned PostgreSQL cluster in .devdb/ on 127.0.0.1:5436
scripts/dev-db.sh init            # later: scripts/dev-db.sh start | stop | status | psql

# 2. Backend
cd backend
python3 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/python manage.py migrate
.venv/bin/python manage.py seed_demo --password 'choose-a-demo-password'   # optional, labelled demo org
LOG_FORMAT=plain .venv/bin/python manage.py runserver 127.0.0.1:8000

# 3. Frontend (second terminal)
cd frontend
npm install
npm run dev                       # http://127.0.0.1:5173, which proxies /api to :8000
```

Open http://127.0.0.1:5173. You can sign in with a demo account printed by `seed_demo`, or
create a business at `/signup`.

## Useful URLs

| URL | What |
|---|---|
| `/api/docs/` | Swagger UI for the live OpenAPI schema |
| `/api/schema/` | OpenAPI 3 YAML (a checked-in copy lives at `docs/openapi.yaml`) |
| `/healthz`, `/readyz` | Liveness and readiness checks |
| `/admin/` | Django admin, for platform operators with `is_staff` only |

## Conventions

- Business operations go in `apps/<domain>/services.py` and run inside `transaction.atomic()`.
  Views never set `status` fields directly.
- Every tenant endpoint uses `OrgScopedMixin`. The isolation test fails if a new route doesn't.
- After changing models, run `python manage.py makemigrations`, then commit the migration together with the model change.
- After changing the API, regenerate the checked-in schema:
  `python manage.py spectacular --file ../docs/openapi.yaml`.
- Run `ruff format . && ruff check .` (backend) and `npm run typecheck` (frontend) before pushing.

## Using Docker instead

`docker compose up --build` runs the production-shaped stack. You need a `.env`, so copy
`.env.example` and set `DJANGO_ENV=development` and `DJANGO_SECURE_SSL_REDIRECT=false` for plain
HTTP. See [deployment.md](deployment.md).
