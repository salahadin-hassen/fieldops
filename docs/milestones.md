# Milestone plan

| # | Scope | Exit criteria |
|---|---|---|
| 0 | Discovery, requirements, architecture, ADRs, security model, project skeleton | Docs in `docs/`, dev DB script, repository skeleton |
| 1 | Core vertical slice: auth and orgs, customers and locations, service requests, estimates with approval, work orders with schedule, assignment and lifecycle, labor, materials and notes, technician workspace, audit log | All PRD acceptance criteria 1–10 pass as backend tests, and the full journey passes as a Playwright test |
| 2 | Schedule board, technician availability, invoices (labor, materials, tax, discount), manual and partial payments, closure gated on payment, `Idempotency-Key`, notification outbox with Celery | Invoice and payment tests, idempotency tests, retry-safety tests for notifications |
| 3 | Hardening: rate-limit review, pg_trgm search indexes, query-count tests, dependency audit in CI, expanded concurrency tests, member invitations | Security checklist in `security.md` fully ticked |
| 4 | Delivery: Compose verified in CI, deploy to a free or approved host, e2e against the deployment | e2e passes against the deployed URL |

## Status

See the "Status" section of the README for what is actually done. This file is the plan.
Milestones 1 and 2 meet their exit criteria (see `docs/testing.md`). The Milestone 2 decisions are
ADR-0008 (invoicing) and ADR-0009 (idempotency keys).

Milestone 3 is done for everything that can be checked without a deployment: every item in the
`security.md` checklist that can be verified locally is ticked with its evidence. Four items need
a deployed host or a pushed repository (headers on the host, TLS and HSTS, CI on GitHub, a
backup drill) and stay open for Milestone 4. The Milestone 3 decision is ADR-0010 (invitations).

Milestone 4 is in progress. Done locally: backup, restore and a restore drill
(`scripts/backup-db.sh`, `restore-db.sh`, `restore-drill.sh`); a TLS front end (Caddy,
`docker-compose.tls.yml`); a read-only deployment verifier (`scripts/verify-deployment.sh`), now
also used by the CI compose job; and a production rehearsal (`scripts/prod-rehearsal.sh`) that
found and fixed two real defects: security headers missing on the app page and assets, and query
strings in gunicorn and nginx access logs. Deployed on 2026-12-16 to https://fieldops.sahelyon.com (tunnel deployment, docs/deployment.md).
The exit criterion is met: all 6 e2e tests pass against the deployed URL. Still open: CI on GitHub
(Actions has not run), and the Docker/VM path, which has never been executed.
