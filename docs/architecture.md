# Architecture

## System overview

```mermaid
flowchart LR
    B[Browser: React SPA] -- same origin, session cookie + CSRF --> P[Reverse proxy<br/>nginx / Vite dev proxy]
    P -- /api, /admin, /healthz --> D[Django + DRF<br/>gunicorn]
    P -- everything else --> S[Static SPA build]
    D --> PG[(PostgreSQL 16)]
    D -- enqueue after commit --> R[(Redis)]
    W[Celery worker] --> R
    W --> PG
```

FieldOps is a **modular monolith** (ADR-0001). It has one deployable Django project with
domain apps, one PostgreSQL database and a React SPA. Redis and Celery handle the asynchronous
work introduced in Milestone 2. Nothing in the request path needs Redis, apart from the shared
rate-limit cache in production.

## Backend layout

```
backend/
  config/            settings, root urls, wsgi, celery
  apps/
    core/            tenancy (org resolution, role permissions), error envelope, pagination,
                     numbering, JSON logging, request-id middleware, health checks
    identity/        User (email login), Organization, Membership, Invitation; auth, membership and
                     invitation APIs (ADR-0010)
    customers/       Customer, ServiceLocation
    servicedesk/     ServiceCategory, ServiceRequest, Estimate, EstimateLine, EstimateDecision
    workorders/      WorkOrder, WorkOrderTransition, AssignmentRecord, LaborEntry,
                     MaterialEntry, WorkNote, TimeOff; state machine; scheduling; schedule board
    billing/         Invoice, InvoiceLine, Payment (ADR-0008)
    notifications/   Notification outbox, Celery tasks (ADR-0006)
    audit/           AuditEvent (append-only, DB-trigger protected)
```

Each domain app follows the same split:

- `models.py` holds schema and invariants (constraints).
- `services.py` holds **all** state-changing business operations. These are plain functions
  that take the acting `Membership`, run in `transaction.atomic()`, lock what they change, and
  write audit events.
- `serializers.py` handles input validation and output shape. It contains no business decisions.
- `views.py` handles HTTP. It resolves the tenant, checks the role, calls a service and serializes the result.

Views never call `.save()` on a status-bearing model directly.

## Domain model

```mermaid
erDiagram
    USER ||--o{ MEMBERSHIP : has
    ORGANIZATION ||--o{ MEMBERSHIP : has
    ORGANIZATION ||--o{ CUSTOMER : owns
    CUSTOMER ||--o{ SERVICE_LOCATION : has
    ORGANIZATION ||--o{ SERVICE_CATEGORY : configures
    CUSTOMER ||--o{ SERVICE_REQUEST : raises
    SERVICE_LOCATION ||--o{ SERVICE_REQUEST : "at"
    SERVICE_CATEGORY ||--o{ SERVICE_REQUEST : classifies
    SERVICE_REQUEST ||--o{ ESTIMATE : "versions"
    ESTIMATE ||--o{ ESTIMATE_LINE : contains
    ESTIMATE ||--o{ ESTIMATE_DECISION : "approval history"
    ESTIMATE ||--o| WORK_ORDER : "converted to (1:1)"
    SERVICE_REQUEST ||--o{ WORK_ORDER : fulfils
    MEMBERSHIP ||--o{ WORK_ORDER : "assigned technician"
    WORK_ORDER ||--o{ WORK_ORDER_TRANSITION : "status history"
    WORK_ORDER ||--o{ ASSIGNMENT_RECORD : "assignment history"
    WORK_ORDER ||--o{ LABOR_ENTRY : records
    WORK_ORDER ||--o{ MATERIAL_ENTRY : records
    WORK_ORDER ||--o{ WORK_NOTE : records
    MEMBERSHIP ||--o{ TIME_OFF : "technician unavailable"
    WORK_ORDER ||--o{ INVOICE : "billed by (one not void)"
    INVOICE ||--o{ INVOICE_LINE : contains
    INVOICE ||--o{ PAYMENT : "money received (voidable)"
    ORGANIZATION ||--o{ NOTIFICATION : "outbox"
    ORGANIZATION ||--o{ IDEMPOTENCY_RECORD : "per user + key"
    ORGANIZATION ||--o{ AUDIT_EVENT : logs
    ORGANIZATION ||--o{ NUMBER_SEQUENCE : "SR/EST/WO/INV counters"
```

Key modelling decisions:

- **Every tenant-owned table has a non-null `organization_id`**, including child tables such as
  lines and entries. Tenant filtering is therefore always a single-column predicate, and the
  column is indexed (usually as the leading column of a composite index).
- **Primary keys are UUIDs.** They don't reveal volume or allow enumeration. People use
  per-organization sequence numbers (`SR-1001`, `EST-1001`, `WO-1001`), which come from a
  row-locked `NumberSequence` table.
- **A work order's customer and location are reached through its service request.** They are not
  copied, so there is one authoritative value.
- **Assignment refers to a `Membership`, not a `User`.** A technician is a person *in an
  organization*, so an assignee from another organization can't be expressed by mistake.
- **Money** is `NUMERIC(12,2)` and quantities are `NUMERIC(10,2)`, computed with Python
  `Decimal` and `ROUND_HALF_UP`. Line totals and estimate totals are computed from lines, not
  stored. Lines can only change in `draft`, so an approved total can never drift.
- **Deletion:** Customer → request → estimate → work order references use `PROTECT`.
  Operational history is never cascade-deleted. Customers are *archived* (`is_archived`) rather
  than deleted once they have history. Child rows of a draft (estimate lines) cascade.
- **Invoices copy, estimates don't.** Unlike the work order, an issued invoice *snapshots* the
  bill-to name, address and email, because a sent document must not change when the customer
  record does (ADR-0008).
- **JSON** is used in two places: `AuditEvent.changes`, a small diff whose shape varies by
  event type, and `IdempotencyRecord.response_body`, a stored response that is replayed as is.
  Nothing is queried through either.

## Tenancy and authorization

Tenancy is URL-scoped (ADR-0003). Every tenant endpoint lives under
`/api/v1/orgs/{org_slug}/`, and `OrgScopedMixin` resolves the request as follows:

```
membership = Membership.objects.get(user=request.user, organization__slug=org_slug, is_active=True)
            → 404 if absent (does not reveal whether the org exists)
```

- Querysets start from `Model.objects.filter(organization=membership.organization)`.
- Creation always sets `organization` from the resolved membership. The request body cannot set it.
- Foreign keys in request bodies (customer, location, category, technician) are validated by
  `OrgScopedRelatedField`. Its queryset is limited to the current organization, so a foreign ID
  returns `400 does_not_exist`.
- Role checks are declared per view action (`required_roles = {"create": MANAGE, …}`) and
  enforced by `HasOrgRole`.
- *Relationship* rules (such as "technician sees only work assigned to them" or "only the
  assignee may start") live in querysets and services, not in the UI.

## API conventions

- **Versioning:** the version is in the URL prefix (`/api/v1/`). Breaking changes require `/api/v2/`.
- **Resources** use plural kebab-case, such as `/service-requests/` and `/work-orders/`.
- **State changes** are `POST` action endpoints (`/work-orders/{id}/start/`) rather than
  `PATCH status`. This mirrors the state machine and gives each action its own permission and payload.
- **Pagination** uses `?page=&page_size=` with `page_size` capped at 100. The response is
  `{count, next, previous, results}`.
- **Filtering and search** use explicit `?status=`, `?customer=`, `?search=` parameters.
  Unknown filter values are ignored, and invalid UUIDs return 400.
- **Errors** always come in one envelope:

  ```json
  {"error": {"code": "invalid_transition", "message": "Cannot start a work order that is draft.", "fields": {}}}
  ```

  | Status | Codes |
  |---|---|
  | 400 | `validation_error` (with `fields`), `parse_error` |
  | 401 | `not_authenticated` |
  | 403 | `permission_denied`, `csrf_failed` |
  | 404 | `not_found` (also returned for resources in other tenants) |
  | 409 | `invalid_transition`, `schedule_conflict`, `already_exists`, `conflict` |
  | 429 | `throttled` |

- **Duplicate requests:** operations that create exactly one thing per parent (estimate → work
  order) are guarded by unique constraints and return `409 already_exists` with the existing ID.
  State transitions are naturally idempotent-safe, because repeating one fails the from-state
  check. Recording a payment requires an `Idempotency-Key` header (ADR-0009,
  `apps/core/idempotency.py`): a retry with the same key replays the stored response, and the
  same key with a different body is `422 idempotency_key_reused`.
- **Documentation:** OpenAPI 3 is generated by drf-spectacular at `/api/schema/` and rendered
  at `/api/docs/`.

## Concurrency

- Each service operation runs in `transaction.atomic()` and locks the rows it transitions with
  `select_for_update()`.
- Number sequences use `SELECT … FOR UPDATE` on the counter row.
- Double-booking is prevented by the exclusion constraint (see
  [domain-state-machines.md](domain-state-machines.md)). `IntegrityError` from that constraint is
  translated to `409 schedule_conflict`.

## Asynchronous work

Notifications use a transactional outbox (ADR-0006). A business operation writes a
`Notification` row in the same transaction and schedules a Celery task with
`transaction.on_commit`. The task locks the row with `FOR UPDATE SKIP LOCKED`, sends it, and
marks it `sent` or records the failure. A periodic sweeper re-enqueues pending rows. Retries can
never repeat the business operation, because only the delivery is retried.

Details as built: `apps/notifications/services.py`. Each event has a `dedupe_key` that is unique
per organization, so the same business event never queues two emails. Backoff runs 30 s, 2 min,
10 min, then 30 min. After 5 attempts the row is `failed` (dead letter) and a manager can retry it
from the Notifications page. Without `REDIS_URL` tasks run eagerly in-process, which is how
development and tests work. Logs carry the notification id and kind, never the address or body.
Retries are driven only by the row's `attempts` and `next_attempt_at`, with no Celery
autoretry, so there is one source of truth.

## Observability

- JSON logs on stdout include `request_id`, method, path *template*, status, duration, user ID
  and organization ID. They contain no bodies, emails, names or addresses.
- An `X-Request-ID` header is accepted (if it is a well-formed UUID) or generated, and echoed back.
- `/healthz` is the liveness check (process up). `/readyz` is the readiness check (database
  reachable, migrations applied).

## Testing strategy

| Layer | Tool | What it proves |
|---|---|---|
| Domain services | pytest + pytest-django against real PostgreSQL | State machines, totals, constraints, conflict detection |
| API | DRF `APIClient` | Status codes, error envelope, role permissions, tenant isolation (systematic cross-tenant sweep) |
| Concurrency | `TransactionTestCase`-style tests with threads | Two racing assignments → one succeeds, one 409 |
| Frontend units | Vitest + React Testing Library | Form validation, permission-dependent UI, error and empty states |
| End to end | Playwright against real servers + DB | The full Milestone 1 journey through the UI, invalid-transition handling, technician isolation |

Tests run against PostgreSQL, never SQLite, because the constraints under test are PostgreSQL features.

## Deployment architecture

See [deployment.md](deployment.md). The production stack is nginx serving the SPA and proxying
`/api`, gunicorn running Django, PostgreSQL 16, Redis 7 and a Celery worker. It runs as Docker
Compose on a single VM. Configuration comes from environment variables
([environment.md](environment.md)).
