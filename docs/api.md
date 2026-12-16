# API reference

The authoritative contract is the OpenAPI 3 schema. The server generates it at `/api/schema/` and
renders it at `/api/docs/`. A checked-in snapshot is at [openapi.yaml](openapi.yaml), with 58
operations. For conventions such as versioning, errors, pagination and actions, see
[architecture.md § API conventions](architecture.md#api-conventions).

## Endpoint map (`/api/v1/`)

| Area | Endpoints | Roles |
|---|---|---|
| Auth | `GET auth/csrf/` · `POST auth/login/` · `POST auth/logout/` · `POST auth/signup/` · `GET auth/me/` | public / signed in |
| Organizations | `POST orgs/` · `GET,PATCH orgs/{slug}/` · `GET orgs/{slug}/overview/` | any member to read; owner to change; managers for overview |
| Members | `GET orgs/{slug}/members/` · `PATCH …/members/{id}/` | managers read; owner writes |
| Invitations | `GET,POST …/invitations/?open=true` · `POST …/{id}/resend/ revoke/` (create and resend return `invite_url` once) | owner |
| Invitation link (public) | `GET invitations/{token}/` · `POST invitations/{token}/accept/` (signed in, matching email) · `POST auth/signup/ {full_name, password, invitation_token}` | link holder |
| Customers | `GET,POST …/customers/` · `GET,PATCH …/customers/{id}/` · `POST …/customers/{id}/locations/` · `PATCH …/locations/{location_id}/` | owner, manager |
| Categories | `GET,POST …/service-categories/` · `PATCH …/{id}/` | managers read; owner writes |
| Service requests | `GET,POST …/service-requests/` · `GET,PATCH …/{id}/` · `POST …/{id}/cancel/` · `GET …/{id}/estimates/` · `GET …/{id}/timeline/` | owner, manager |
| Estimates | `GET,POST …/estimates/` · `GET,PATCH …/{id}/` · `POST …/{id}/lines/` · `PATCH,DELETE …/{id}/lines/{line_id}/` · `POST …/{id}/submit/ withdraw/ approve/ reject/ revise/ convert/` | owner, manager |
| Work orders | `GET …/work-orders/` · `GET …/{id}/` · `POST …/{id}/schedule/ assign/ unassign/ start/ pause/ resume/ submit/ request-rework/ approve/ close/ cancel/` · `POST …/{id}/labor/ materials/ notes/` | technicians: only their assigned jobs, and only assignee actions; managers: everything else |
| Schedule | `GET …/schedule/?date=YYYY-MM-DD&days=1..7`: technicians, their work orders and time off in one call | owner, manager |
| Time off | `GET,POST …/time-off/?technician=&from=&to=` · `POST …/time-off/{id}/cancel/` | owner, manager |
| Invoices | `GET …/invoices/?status=draft,issued,paid,void,unpaid&work_order=&customer=` · `POST …/invoices/ {work_order}` · `GET,PATCH …/{id}/` · `POST …/{id}/lines/` · `PATCH,DELETE …/{id}/lines/{line_id}/` · `POST …/{id}/issue/ void/` · `POST …/{id}/payments/` (**requires `Idempotency-Key`**) · `POST …/{id}/payments/{payment_id}/void/` | owner, manager |
| Notifications | `GET …/notifications/?status=pending,sent,failed` · `POST …/{id}/retry/` (only from `failed`) | owner, manager |
| Audit | `GET …/audit-events/?target_id=&target_type=&action=` | owner, manager |

## Example: assign with a conflict

```http
POST /api/v1/orgs/acme/work-orders/7f11…/assign/
X-CSRFToken: …
{"technician": "3c2e…"}

409 Conflict
{"error": {"code": "schedule_conflict",
           "message": "The technician is already booked on WO-1004 (2026-12-15 09:00–11:00 UTC).",
           "fields": {},
           "conflicting_work_order": {"id": "a91d…", "reference": "WO-1004"}}}
```

## Example: recording a payment safely

```http
POST /api/v1/orgs/acme/invoices/7c1e…/payments/
Idempotency-Key: 0b8f3c8e-51a4-4c43-9a55-2d7f0c3b9e11
X-CSRFToken: …

{"amount": "100.00", "method": "check", "reference": "1042", "received_on": "2026-12-16"}
```

| Situation | Response |
|---|---|
| First request | `201` with the updated invoice |
| Same key and body again (double click, retry after a timeout) | the same `201` body, header `Idempotent-Replayed: true`, no second payment |
| Same key, different body | `422 idempotency_key_reused` |
| No key, or a malformed one | `400 idempotency_key_required` |
| Amount above the balance | `400` with `fields.amount`; the key is **not** used up, so it can be retried after a fix |

A payment is a record of money received outside FieldOps. No endpoint charges a card or contacts
a payment provider.

