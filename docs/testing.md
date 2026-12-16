# Testing guide

| Suite | Command | Needs | Count |
|---|---|---|---|
| Backend (pytest) | `cd backend && .venv/bin/pytest` | dev DB running (`scripts/dev-db.sh start`) | 153 |
| Frontend unit (Vitest + RTL) | `cd frontend && npm test` | nothing | 14 |
| End to end (Playwright) | `cd frontend && npx playwright test` | dev DB cluster running; starts its own servers | 4 |
| Against a deployment | `E2E_BASE_URL=https://… npx playwright test` | a deployed instance that allows sign-up | 4 |

pytest creates `test_fieldops` and reuses it between runs (`--reuse-db`). Add `--create-db`
after changing migrations. Playwright **drops and recreates** the dedicated `fieldops_e2e`
database on every run (`scripts/e2e-backend.sh`). It never touches `fieldops`.

## What is covered, by risk

| Risk | Where |
|---|---|
| Cross-tenant access, for every route and method, plus foreign IDs in bodies | `apps/core/tests/test_tenant_isolation.py`. It walks the URL configuration, so new routes are covered automatically |
| Role permissions (technician vs manager vs owner, last owner) | `apps/core/tests/test_permissions.py` |
| Work-order lifecycle: invalid transitions, assignee-only actions, replay | `apps/workorders/tests/test_state_machine.py` |
| Double-booking, including a real two-thread race and the database constraint bypassing the app | `apps/workorders/tests/test_scheduling.py` (marked `concurrency`) |
| Duplicate conversion under concurrency | `test_concurrent_conversions_create_one_work_order` |
| Estimate rules: rounding, draft-only edits, one live estimate (in the database), revisions | `apps/servicedesk/tests/test_estimates.py` |
| Auth: generic failures, CSRF including login CSRF, throttling, session end | `apps/identity/tests/test_auth.py` |
| Audit log is append-only, including the database trigger | `apps/audit/tests/test_audit.py` |
| No PII in access logs; error envelope; OpenAPI served | `apps/core/tests/test_observability.py` |
| The whole Milestone 1 journey through the API | `apps/workorders/tests/test_workflow.py` |
| UI shows only server-allowed actions; conflict and 404 handling; validation | `frontend/src/**/*.test.tsx` |
| The whole journey through the real UI; isolation; invalid transitions; mobile fit | `frontend/e2e/*.spec.ts` |

The tests use real PostgreSQL. SQLite can't run them, because the exclusion constraint, partial
unique indexes and triggers under test are PostgreSQL features.
