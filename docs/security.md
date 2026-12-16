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
4. **App ↔ background workers.** Tasks receive IDs only and re-read state from the database. The
   broker (Redis) holds no business data, only notification ids.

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
| T8 | Brute-force login | DRF scoped throttle `auth` (10 requests/min per IP), plus at most 10 failed sign-ins per account in 15 minutes from any number of IPs, applied to unknown emails too. Django password validators. Generic "invalid credentials" message with no user enumeration | `test_login_is_rate_limited`, `test_failed_logins_are_limited_per_account_across_ips` |
| T9 | CSRF | Session auth with Django CSRF. The SPA sends `X-CSRFToken`. `SameSite=Lax` cookies. No CORS, because the API and SPA share an origin | CSRF test with `enforce_csrf_checks` |
| T10 | Session theft | `HttpOnly` session cookie, `Secure` in production, session key rotated at login, logout flushes the session, 2-week maximum age | Settings check (`manage.py check --deploy` in CI) |
| T11 | XSS | React escapes by default. No `dangerouslySetInnerHTML`. CSP `default-src 'self'` set by nginx. The API returns JSON only | Code review, CSP header |
| T12 | SQL injection | ORM only, with no raw SQL built from input. Search uses parameterised `icontains` | Code review |
| T13 | PII in logs | The request logger records the path *route template*, status, IDs and duration only. No bodies, no query strings. gunicorn's access log is off; nginx logs JSON with `$uri` (no query string); Caddy's log filter deletes the query, `Cookie` and `Authorization` | Logging test; the production rehearsal greps its server logs for query strings |
| T14 | Audit tampering | No update or delete API. Model `save()` refuses updates. A PostgreSQL trigger blocks `UPDATE`/`DELETE` on `audit_auditevent` | Audit test |
| T15 | Secrets in the repository, or placeholders in production | Settings read from the environment. `.env.example` holds placeholders only. Production refuses to start without `DJANGO_SECRET_KEY`, or with a secret key or database password that contains `change-me` or is too short | `test_settings_guard.py` |
| T16 | Vulnerable dependencies | Pinned versions. CI runs `pip-audit --strict` (runtime and dev requirements) and `npm audit --audit-level=moderate` (including dev tools, which run in CI), and **fails the build** on findings. Dependabot opens weekly update PRs | Local run 2026-12-16: 0 findings each, after upgrading zod 3→4 (high, GHSA-mrhx-c7xc-m3w5) and vitest 3→5 (critical, dev only) |
| T17 | Malicious file uploads | Not accepted yet. Planned: size cap, content-type sniffing, private object storage, served through signed URLs | — |
| T18 | Duplicate payment from a double submit or a retried request | `Idempotency-Key` stored in the business transaction, unique per org and user; a concurrent duplicate blocks on the unique index and replays the winner (ADR-0009) | `test_idempotency.py`, including a two-thread race; Playwright double-click |
| T19 | Payment larger than what is owed, or edits to a sent invoice | Row locks on work order then invoice; amount ≤ balance; issued invoices are frozen (409); payments are voided with a reason, never deleted; closed jobs' payments are final | `test_invoices.py` |
| T20 | Technician sees prices or billing | Invoice and notification endpoints are manager-only; the work-order `invoice` and `estimate` fields are empty for technicians | `test_technicians_cannot_read_or_change_invoices`, isolation sweep |
| T21 | A simulated payment presented as real | There is no payment-provider integration. The UI states that payments record money received outside FieldOps, and the card method is labelled "taken outside FieldOps" | Code review |
| T22 | Email addresses or message bodies in logs | Delivery logs carry the notification id and kind only. The stored `last_error` is truncated and shown only to managers | `test_logs_do_not_contain_addresses` |
| T24 | Account enumeration through team management | Members join only by invitation. The create response is identical for registered and unregistered emails (ADR-0010) | `test_response_does_not_reveal_whether_an_email_is_registered` |
| T25 | Stolen or guessed invitation link | 256-bit random token stored as SHA-256. Single use, 7-day expiry, rotated on resend, revocable. Accepting needs a signed-in account with the invited email, and signing up through the link takes the email from the invitation. The token is removed from the stored email after sending. Link lookups are throttled (20/min), and every unusable link gets the same 404 | `test_invitations.py` |
| T26 | FieldOps used to relay unwanted email | Only owners can invite. Creating and resending are throttled to 30/hour per owner, with at most 5 sends per invitation | `test_sending_invites_is_rate_limited` |
| T27 | Slow queries as a denial of service (N+1 on lists, sequential-scan search) | Every list endpoint has a fixed query count, independent of row count. Substring search uses pg_trgm GIN indexes matching the SQL Django emits. Page size is capped | `test_query_counts.py`, `test_search_indexes.py` |
| T23 | Notification retry repeats the business change | Only delivery is retried; the business transaction has already committed. A per-event `dedupe_key` prevents duplicate rows | `test_manual_retry_resends_only_the_message`, `test_same_business_event_is_never_queued_twice` |

## Rate limits (reviewed in Milestone 3)

| Scope | Limit | Applies to | Why this number |
|---|---|---|---|
| `anon` | 60/min per IP | Any anonymous request | The SPA makes a handful of anonymous calls per page |
| `user` | 600/min per user | Any signed-in request | A busy dispatcher makes about 1 call/s. This only stops runaway clients |
| `auth` | 10/min per IP | Login, sign-up | Slows password guessing from one address |
| Per account | 10 failures / 15 min | Login, per email (hashed), all IPs | Stops guessing that is spread across many IPs. Trade-off: someone can lock an account for 15 minutes |
| `invitation` | 20/min per IP or user | Invitation link lookup and accept | Tokens are unguessable anyway. This keeps scanning noisy and cheap to spot |
| `invitation_send` | 30/hour per owner | Create and resend invitation | Each one sends an email |

Limits are kept in the Django cache. With `REDIS_URL` set they are shared by all workers;
without it they are counted per process. All values can be overridden through the environment
(`THROTTLE_*`, `LOGIN_FAILURES_PER_ACCOUNT`). Payment recording is protected by idempotency
keys and row locks rather than a lower rate limit.

## Security checklist

Ticked items name their evidence. Items that can only be checked on a running deployment are
left open for Milestone 4. They are not claimed.

- [x] Tenant isolation for every route and method, including foreign IDs in bodies: isolation sweep
- [x] Role checks per action; technicians never see prices, billing or other jobs: permission tests
- [x] CSRF on every session write, including login, sign-up and invitation accept: CSRF tests
- [x] Passwords hashed with PBKDF2 (Django default), validators with a 10-character minimum
- [x] Login: generic errors, per-IP and per-account limits: throttle tests
- [x] Account enumeration closed in team management (invitations): T24 test
- [x] Invitation tokens hashed, single use, expiring, bound to the email: invitation tests
- [x] Duplicate payments impossible, including concurrent double submits: idempotency tests
- [x] Rules spanning tables (time off vs jobs, overpayment, last owner) hold under real races: `test_concurrency.py`
- [x] Audit log append-only, enforced by a database trigger: audit tests
- [x] No PII in access or notification logs: logging tests
- [x] Production refuses missing or placeholder secrets: settings guard tests
- [x] `manage.py check --deploy --fail-level WARNING` clean with production settings (one documented silence, HSTS preload)
- [x] Dependency audits clean and blocking in CI configuration; Dependabot configured
- [x] Bounded query counts and indexed search: query-count and index tests
- [x] No file uploads accepted
- [x] Rate limits reviewed and documented (table above)
- [x] CSP and security headers observed on the deployed host: `scripts/verify-deployment.sh https://fieldops.sahelyon.com` passed every check on 2026-12-16 (page, asset and API response). The live edge is Caddy (`deploy/tunnel/Caddyfile`); the nginx config (`frontend/security-headers.conf`, included in every location) is checked only by the rehearsal and the CI compose job
- [x] TLS and HSTS on the real domain: certificate valid, HTTP redirects to HTTPS, HSTS one year on every response type, Secure cookies (verifier, 2026-12-16). TLS is Cloudflare's; Caddy-with-Let's-Encrypt on a VM (`deploy/Caddyfile`) is not yet exercised
- [ ] CI pipeline green on GitHub. The repository is pushed (public), but GitHub Actions has not started a run on any push; Actions is probably disabled in the repository settings
- [x] Backup and restore drill for the production database: `scripts/restore-drill.sh` on `fieldops_live`, 2026-12-16, 34 tables and 615 rows matched. Nightly backups (`fieldops-backup.timer`, newest 14 kept locally), plus an encrypted copy (GnuPG AES-256) in Workers KV, also newest 14. A download-and-decrypt round trip gave a byte-identical dump

## Session and cookie settings (production)

`SESSION_COOKIE_SECURE`, `CSRF_COOKIE_SECURE`, `SECURE_HSTS_SECONDS`, `SECURE_PROXY_SSL_HEADER`
(behind nginx), `SESSION_COOKIE_SAMESITE=Lax`, `X_FRAME_OPTIONS=DENY` and
`SECURE_CONTENT_TYPE_NOSNIFF` are all switched on when `DJANGO_ENV=production`.

## Known gaps

See [known-limitations.md](known-limitations.md).
