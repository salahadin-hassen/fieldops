# Testing guide

| Suite | Command | Needs | Count |
|---|---|---|---|
| Backend (pytest) | `cd backend && .venv/bin/pytest` | dev DB running (`scripts/dev-db.sh start`) | 259 |
| Frontend unit (Vitest + RTL) | `cd frontend && npm test` | nothing | 26 |
| End to end (Playwright) | `cd frontend && npx playwright test` | dev DB cluster running; starts its own servers | 6 |
| Against a deployment | `E2E_BASE_URL=https://… npx playwright test` | a deployed instance that allows sign-up | 6 (passed against https://fieldops.sahelyon.com, 2026-12-16) |
| Production rehearsal | `scripts/prod-rehearsal.sh` | dev DB cluster running; built frontend deps | verifier + 6 e2e |
| Deployment verifier | `scripts/verify-deployment.sh [--local] <url>` | a running stack (read-only) | ~20 checks |
| Restore drill | `scripts/restore-drill.sh` | dev DB cluster running | row counts of every table |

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
| Invoice math (discount, tax, rounding), draft-only edits, issue rules, bill-to snapshot, one live invoice, void rules, close gated on payment, technician 403 | `apps/billing/tests/test_invoices.py` |
| Payments: partial, overpayment, future date, void and status revert, closed-job guard | `apps/billing/tests/test_invoices.py` |
| Idempotency: missing key, replay, key reuse with a different body, failure not stored, per-user scope, **two-thread double submit records one payment** | `apps/core/tests/test_idempotency.py` |
| Notifications: enqueue on each event, dedupe, nothing sent on rollback, broker down at commit, backoff, dead letter after 5, manual retry only from failed, retry never repeats the business op, no addresses in logs | `apps/notifications/tests/test_notifications.py` |
| Invitations: accept, sign up through a link (email from the invitation), wrong account, single use, expiry, resend rotation, revoke, hashed token, link removed from the sent email, no enumeration, send rate limit, accept-vs-revoke race | `apps/identity/tests/test_invitations.py` |
| Per-account login limit across IPs, also for unknown emails | `apps/identity/tests/test_auth.py` |
| Races: reschedule vs time off, two payments with different keys vs the balance, owners demoting each other | `apps/core/tests/test_concurrency.py` |
| N+1: every list endpoint uses the same number of queries for 1 row as for 4 | `apps/core/tests/test_query_counts.py` |
| Search indexes match Django's SQL (the planner uses them) | `apps/core/tests/test_search_indexes.py` |
| Production refuses placeholder secrets | `apps/core/tests/test_settings_guard.py` |
| Time off: conflicts in both directions, cancel frees the slot, schedule board payload | `apps/workorders/tests/test_availability.py` |
| Payment form reuses one key across a retry after a dropped connection; close offered only when paid | `frontend/src/pages/Invoices.test.tsx`, `WorkOrderDetail.test.tsx` |
| UI shows only server-allowed actions; conflict and 404 handling; validation | `frontend/src/**/*.test.tsx` |
| The whole journey through the real UI; isolation; invalid transitions; mobile fit | `frontend/e2e/*.spec.ts` |

The tests use real PostgreSQL. SQLite can't run them, because the exclusion constraint, partial
unique indexes and triggers under test are PostgreSQL features.
