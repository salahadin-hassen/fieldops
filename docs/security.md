# Security model and threat model

## Assets

- Customer PII: names, phone numbers, emails, addresses, site access notes.
- Commercial data: estimates, prices, approvals.
- Operational integrity: who did what work, when, and in what state.
- Accounts: credentials and sessions.

## Trust boundaries

1. **Browser ↔ API.** Everything from the client is untrusted, including org slugs, IDs, roles and statuses.
2. **Tenant ↔ tenant.** Organizations share tables and must never see each other's rows.
3. **Role ↔ role, within a tenant.** Technicians see only the work assigned to them.
4. **App ↔ background workers** (Milestone 2). Tasks receive IDs only and re-read state from the database.

## Threats and mitigations

| # | Threat | Mitigation | Verified by |
|---|---|---|---|
| T1 | User of org A reads or changes org B data by changing the slug in the URL | Membership resolved server-side from `(request.user, slug, is_active)`. If it is missing the API returns **404**, not 403, so the org's existence isn't revealed | `test_tenant_isolation.py` sweeps every tenant route |
| T2 | User of org A refers to org B objects by UUID in a body (IDOR through foreign keys) | `OrgScopedRelatedField` limits the queryset to the current org. Services also assert `obj.organization_id == membership.organization_id` | Isolation tests post foreign IDs |
| T3 | User sets `organization`, `status`, `created_by` or totals in the body | Serializers declare these read-only. The organization always comes from the resolved membership | API tests |
| T4 | Technician reads other jobs, customers or estimates | The technician queryset is `assigned_technician = me`. Customer, request and estimate endpoints require the manager role | Permission tests |
| T5 | Technician changes the job lifecycle beyond their rights | The state machine declares the allowed roles per action plus an assignee check | State-machine tests |
| T6 | Role escalation (a manager makes themselves owner) | Only owners can change memberships. The last active owner cannot be demoted or deactivated | Membership tests |
| T7 | Double-booking through races | PostgreSQL exclusion constraint, plus a row lock on the work order | Concurrency test |
| T8 | Brute-force login | DRF scoped throttle `auth` (10 requests/min per IP). Django password validators. Generic "invalid credentials" message with no user enumeration | Throttle test |
| T9 | CSRF | Session auth with Django CSRF. The SPA sends `X-CSRFToken`. `SameSite=Lax` cookies. No CORS, because the API and SPA share an origin | CSRF test with `enforce_csrf_checks` |
| T10 | Session theft | `HttpOnly` session cookie, `Secure` in production, session key rotated at login, logout flushes the session, 2-week maximum age | Settings check (`manage.py check --deploy` in CI) |
| T11 | XSS | React escapes by default. No `dangerouslySetInnerHTML`. CSP `default-src 'self'` set by nginx. The API returns JSON only | Code review, CSP header |
| T12 | SQL injection | ORM only, with no raw SQL built from input. Search uses parameterised `icontains` | Code review |
| T13 | PII in logs | The request logger records the path *route template*, status, IDs and duration only. No bodies, no query strings | Logging test |
| T14 | Audit tampering | No update or delete API. Model `save()` refuses updates. A PostgreSQL trigger blocks `UPDATE`/`DELETE` on `audit_auditevent` | Audit test |
| T15 | Secrets in the repository | Settings read from the environment. `.env.example` holds placeholders only. Production refuses to start without `DJANGO_SECRET_KEY` | Settings guard |
| T16 | Vulnerable dependencies | Pinned versions. CI runs `pip-audit` and `npm audit --omit=dev` (Milestone 3 makes these blocking) | CI |
| T17 | Malicious file uploads (Milestone 2 and later) | Not accepted in Milestone 1. Planned: size cap, content-type sniffing, private object storage, served through signed URLs | — |

## Session and cookie settings (production)

`SESSION_COOKIE_SECURE`, `CSRF_COOKIE_SECURE`, `SECURE_HSTS_SECONDS`, `SECURE_PROXY_SSL_HEADER`
(behind nginx), `SESSION_COOKIE_SAMESITE=Lax`, `X_FRAME_OPTIONS=DENY` and
`SECURE_CONTENT_TYPE_NOSNIFF` are all switched on when `DJANGO_ENV=production`.

## Known gaps

See [known-limitations.md](known-limitations.md).
