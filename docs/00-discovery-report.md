# Milestone 0 — Technical discovery report

Date: 2026-12-14. Author: engineering lead.

## 1. Project directory status

- `~/projects/fieldops` did not exist. It was created empty, with a fresh Git repository on `main`.
  No existing work was overwritten.
- Neighbouring projects in `~/projects` were left untouched. One of them (CatalogPulse) already
  runs a user-owned PostgreSQL cluster for development, and this project reuses that pattern.

## 2. Runtime and toolchain

| Tool | Status | Consequence |
|---|---|---|
| Python 3.12.3, `venv`, pip | Available | Backend runs in `backend/.venv` |
| Node 24.21, npm 11.19 | Available | Frontend toolchain |
| PostgreSQL 16 server binaries | Available | System cluster is not usable (role has no CREATEDB), so `scripts/dev-db.sh` runs a **user-owned cluster** in `.devdb/` on `127.0.0.1:5436` |
| Playwright + Chromium | Available (cached browsers) | End-to-end tests run locally |
| Docker / Docker Compose | **Missing** | Dockerfiles and Compose files are written but **cannot be built or run on this machine**. They are verified only in CI (GitHub Actions), and this is stated wherever it matters |
| Redis server | **Missing** | Nothing in the request path depends on Redis. Notifications use a transactional outbox (ADR-0006). Tests run Celery tasks synchronously. Redis is used in Compose and production only |
| `gh` CLI | Missing | No GitHub automation from this machine. CI is a workflow file |
| Memory | ~1 GB free of 7.6 GB | Avoid running many heavy processes at once. E2E tests use a single worker |
| Network to PyPI / npm | Available | Dependencies are pinned |

## 3. Proposed product requirements

See [product-requirements.md](product-requirements.md).

## 4. Core domain entities and relationships

See [architecture.md § Domain model](architecture.md#domain-model) and the ER diagram there.

## 5. Proposed architecture

A Django and DRF modular monolith with a React SPA served on the same origin. It is documented in
[architecture.md](architecture.md), and the decisions are recorded as ADRs in [adr/](adr/).

## 6. Authentication and tenant isolation

These use session cookies with CSRF (ADR-0002) and URL-scoped tenancy, where membership is
resolved on the server for every request (ADR-0003). See [security.md](security.md).

## 7. Main security risks

The full threat model is in [security.md](security.md). The top risks are:

1. Cross-tenant access through guessed IDs or foreign keys in request bodies (IDOR).
2. A technician reading or changing work they are not assigned.
3. Business state changed by direct field writes that bypass the lifecycle rules.
4. Double-booking under concurrent dispatch.
5. Brute-force login attempts and session theft.
6. Customer PII leaking into logs.

## 8. API structure

The API lives under `/api/v1/`, and tenant resources live under `/api/v1/orgs/{org_slug}/…`.
State changes use explicit action endpoints. See [architecture.md § API conventions](architecture.md#api-conventions).

## 9. Testing strategy

See [architecture.md § Testing strategy](architecture.md#testing-strategy).

## 10. Milestone plan

See [milestones.md](milestones.md).
