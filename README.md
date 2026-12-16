# FieldOps

[![CI](https://github.com/salahadin-hassen/fieldops/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/salahadin-hassen/fieldops/actions/workflows/ci.yml)

Field service management for maintenance, repair and installation businesses. FieldOps takes a
job from the customer's first call to the completed work order. Along the way, the server enforces
the business rules: who may do what, in which order, and without double-booking anyone.

```
Customer request → Estimate → Customer approval → Work order → Schedule + assign
→ Technician works (labor, materials, notes) → Review → Completed
```

## Status

Milestones 1 (core workflow), 2 (scheduling, invoicing, payments, notifications) and 3
(hardening, invitations) are **implemented and verified locally**. Milestone 4 (deployment) is
**live at https://fieldops.sahelyon.com**: served from the author's machine through Cloudflare (a
Worker, Workers VPC and a tunnel). See [docs/deployment.md](docs/deployment.md) for how, and for its
limits: it is down whenever that machine is offline. The security checklist in
[docs/security.md](docs/security.md#security-checklist) lists what is verified and what is open.

| Verified on this machine | Not verified |
|---|---|
| 259 backend tests on PostgreSQL 16, including the tenant-isolation sweep and concurrency races (double-booking, duplicate conversion, duplicate payment, overpayment, time off, invitations, last owner), N+1 query counts and search-index use | Docker images and Compose, including the Celery worker and beat. No Docker here; CI job `compose` covers them |
| 26 frontend unit tests, strict TypeScript, production build with route-level code splitting | The Celery worker against a real Redis broker. Locally tasks run eagerly |
| 6 Playwright end-to-end tests: request through invoice, payment and close in the UI; invitation by link; cross-org isolation; invalid transitions; time off on the schedule board; mobile layout | GitHub Actions has not run yet. The repository has not been pushed |
| **Live:** `verify-deployment.sh` passes every check against https://fieldops.sahelyon.com (TLS, redirect, HSTS, CSP and the other headers, cookies, caching, admin path), all 6 e2e tests pass against it, and a restore drill of its database passed | Uptime: the live instance runs on one personal machine, with no Redis and no worker |
| `manage.py check --deploy` with production settings; OpenAPI schema validates with no warnings; `pip-audit` and `npm audit` report 0 findings | Real email delivery. The default backend prints emails; no SMTP provider is configured |
| Production rehearsal: production settings behind a stand-in edge with the real security-header config; deployment verifier passes and all 6 e2e tests pass. Backup → restore drill on the dev database: every table's row count matches | Docker images and the single-VM Compose + Caddy setup. CI on GitHub has not run |

## What it does today

- **Organizations and roles:** owner, manager (dispatcher) and technician. One person can belong to
  several businesses. Every request resolves the caller's membership on the server; other tenants'
  data returns `404`.
- **Customers:** contact details (normalized), multiple service locations with access notes,
  search, and history.
- **Service requests:** per-organization numbers (`SR-1001`), priority, category, cancellation with a reason, and a timeline.
- **Estimates:** labor and material lines with totals computed on the server (half-up rounding, tax).
  The flow is draft → sent → approved or rejected, and only drafts can be edited. Revisions create
  a new version and keep the old one. Each approval records who approved, how, and the total they
  agreed to.
- **Work orders:** exactly one per approved estimate, with an enforced lifecycle (draft →
  scheduled → assigned → in progress ⇄ on hold → review ⇄ rework → completed → closed, plus
  cancel). The UI offers only the actions the server says are allowed.
- **Dispatch:** a PostgreSQL exclusion constraint makes it impossible to give a technician two
  overlapping active jobs, even under concurrent requests.
- **Technician workspace:** a phone-friendly "My jobs" screen and job details including site access notes.
  Technicians start, pause and submit work, and record labor, materials and notes. They can't see
  prices, other jobs or the customer list.
- **Schedule board:** one day per screen, technicians in rows, with jobs and time off. Time off
  is a second exclusion constraint: nobody can be booked while they're off, and time off can't
  be added on top of booked work.
- **Invoices:** drafted from the approved estimate when the job is completed, adjustable while
  a draft (lines, discount, tax, due date), and frozen when issued with a snapshot of the bill-to
  details. One live invoice per job, enforced in the database.
- **Payments:** partial payments, overpayment rejected, voids with a reason (never deleted).
  Recording needs an `Idempotency-Key`, so a double click or a retried request records the
  money once. **Payments record money received outside FieldOps; nothing is charged.** A job
  closes only when its invoice is paid.
- **Notifications:** emails for assignment, reassignment, ready-for-review, rework, the
  customer's estimate decision, and the issued invoice. They go through a transactional outbox
  delivered by Celery, with backoff and a dead-letter state that a manager can retry from the UI.
- **Team invitations:** owners invite by email with a role. The link works once, expires in 7
  days, and only for the invited email; new people create their account from it.
- **Hardening:** per-account login limits on top of per-IP ones; trigram-indexed search; fixed
  query counts on every list; production refuses placeholder secrets; blocking dependency audits.
- **Audit log:** append-only, enforced by a database trigger, and readable by managers.

## Quick start

```bash
scripts/dev-db.sh init                                    # user-owned PostgreSQL on :5436
cd backend && python3 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
.venv/bin/python manage.py migrate
.venv/bin/python manage.py seed_demo --password 'pick-a-demo-password'
.venv/bin/python manage.py runserver 127.0.0.1:8000
# in another terminal
cd frontend && npm install && npm run dev                 # http://127.0.0.1:5173
```

`seed_demo` creates **Northwind Climate Services (Demo)**, a clearly labelled demonstration
organization. Its sign-ins use the reserved `.invalid` domain. Every demo record is created through
the same domain services as real data, so its history is genuine.

## Stack

Django 5.2 LTS, Django REST Framework, drf-spectacular, PostgreSQL 16 · React 19, TypeScript
(strict), Vite, React Router, TanStack Query, react-hook-form + zod, Tailwind CSS 4 · pytest,
Vitest + Testing Library, Playwright · Docker Compose, nginx, gunicorn, GitHub Actions.

## Documentation

| Topic | Document |
|---|---|
| Discovery report (Milestone 0) | [docs/00-discovery-report.md](docs/00-discovery-report.md) |
| Product requirements | [docs/product-requirements.md](docs/product-requirements.md) |
| Architecture, domain model, ER diagram, API conventions | [docs/architecture.md](docs/architecture.md) |
| Decisions | [docs/adr/](docs/adr/) |
| State machines | [docs/domain-state-machines.md](docs/domain-state-machines.md) |
| Invitations | [ADR-0010](docs/adr/0010-email-invitations.md) |
| Invoicing, payments, idempotency, notifications | [ADR-0008](docs/adr/0008-invoicing-from-approved-work.md), [ADR-0009](docs/adr/0009-idempotency-keys.md), [ADR-0006](docs/adr/0006-notification-outbox.md) |
| Security, threat model, auth and tenancy | [docs/security.md](docs/security.md), [ADR-0002](docs/adr/0002-session-auth.md), [ADR-0003](docs/adr/0003-url-scoped-tenancy.md) |
| API | [docs/api.md](docs/api.md), [docs/openapi.yaml](docs/openapi.yaml), live at `/api/docs/` |
| Local development | [docs/development.md](docs/development.md) |
| Testing | [docs/testing.md](docs/testing.md) |
| Deployment | [docs/deployment.md](docs/deployment.md) |
| Environment variables | [docs/environment.md](docs/environment.md) |
| Known limitations | [docs/known-limitations.md](docs/known-limitations.md) |
| Milestones | [docs/milestones.md](docs/milestones.md) |

## Repository layout

```
backend/    Django project: config/ (settings, urls), apps/<domain>/ (models, services, views, tests)
frontend/   React SPA: src/api, src/components/ui, src/features, src/pages; e2e/ (Playwright)
docs/       Requirements, architecture, ADRs, guides, OpenAPI snapshot
scripts/    dev-db.sh (local PostgreSQL), e2e-backend.sh (fresh DB for Playwright)
```
