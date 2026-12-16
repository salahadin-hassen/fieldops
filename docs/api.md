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
| Members | `GET,POST orgs/{slug}/members/` · `PATCH …/members/{id}/` | managers read; owner writes |
| Customers | `GET,POST …/customers/` · `GET,PATCH …/customers/{id}/` · `POST …/customers/{id}/locations/` · `PATCH …/locations/{location_id}/` | owner, manager |
| Categories | `GET,POST …/service-categories/` · `PATCH …/{id}/` | managers read; owner writes |
| Service requests | `GET,POST …/service-requests/` · `GET,PATCH …/{id}/` · `POST …/{id}/cancel/` · `GET …/{id}/estimates/` · `GET …/{id}/timeline/` | owner, manager |
| Estimates | `GET,POST …/estimates/` · `GET,PATCH …/{id}/` · `POST …/{id}/lines/` · `PATCH,DELETE …/{id}/lines/{line_id}/` · `POST …/{id}/submit/ withdraw/ approve/ reject/ revise/ convert/` | owner, manager |
| Work orders | `GET …/work-orders/` · `GET …/{id}/` · `POST …/{id}/schedule/ assign/ unassign/ start/ pause/ resume/ submit/ request-rework/ approve/ close/ cancel/` · `POST …/{id}/labor/ materials/ notes/` | technicians: only their assigned jobs, and only assignee actions; managers: everything else |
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
