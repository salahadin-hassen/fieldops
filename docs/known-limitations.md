# Known limitations (Milestone 1)

Stated plainly so nobody mistakes them for features.

## Product scope

- **No invoicing, payments, notifications or schedule board yet.** These are Milestone 2. Work
  orders can be `closed` after completion, but closing is not yet gated on payment.
- **No customer portal.** Staff record customer approvals and note who approved and how.
- **Members must already have an account.** An owner adds people by email after they sign up.
  There are no email invitations yet. This also means an owner can learn whether an email is
  registered, which is an accepted trade-off for v1.
- **Only members with the technician role can be assigned work.** A membership has exactly one
  role, so an owner who also does field work needs a separate technician account.
- **No file or photo evidence uploads.** Uploads are not accepted at all yet, so they cannot be abused.
- **Labor and material entries are append-only.** Corrections need a note, until manager edit and
  void with audit arrives in Milestone 2.
- **Money is a single currency (USD formatting in the UI).** Tax is one rate per estimate.
- **Times display in the browser's time zone.** The organization time-zone setting is stored but
  not yet used for display.

## Engineering

- **Docker and Compose were not run locally** (no Docker on the authoring machine). They are
  verified only by the CI `compose` job.
- **Celery and Redis-backed background work are not implemented.** Redis is used only as a cache
  in production.
- **Search uses `icontains`** without trigram indexes. That is fine for thousands of customers;
  `pg_trgm` is planned for Milestone 3.
- **Django admin static files** are not served by the production stack. The admin works but is
  unstyled. It is meant only for operators.
- **The frontend bundle is about 530 kB (160 kB gzipped) in one chunk.** Route-level code
  splitting is planned for Milestone 3.
- **Dependency audits in CI are advisory** (they don't fail the build) until Milestone 3.
- **PostgreSQL row-level security** is not used. Isolation is enforced in the application and
  covered by tests. Row-level security is a candidate second layer (ADR-0003).
