# Known limitations (through Milestone 2)

Stated plainly so nobody mistakes them for features.

## Product scope

- **Payments are records, not transactions.** FieldOps does not charge cards or connect to a
  payment provider. That needs explicit approval and is out of scope.
- **No credit notes or refunds.** A mistaken payment can be voided until the job is closed. After
  closing, money on the job is final. An issued invoice is corrected by voiding it (only while it
  has no live payments) and creating a new one.
- **Invoices are not sent as PDFs.** Issuing emails the customer a summary with the total and due
  date (when the customer has an email). There is no PDF rendering or customer payment page.
- **Draft invoice edits are not individually audited.** Creation, issue, void and every payment
  are audited; line and discount edits on a draft are not, because the issued snapshot is what
  counts.
- **Notifications are email only**, staff-facing plus the customer invoice email. No SMS, no in-app
  inbox, and no per-user notification preferences.
- **Idempotency records are kept indefinitely.** A periodic purge is a follow-up.
- **The schedule board shows one day, 06:00–20:00.** Work outside those hours is clamped to the
  edge. There is no drag-and-drop dispatching: scheduling and assignment happen on the work order.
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
- **The Celery worker has not run against a real Redis broker on the authoring machine** (no Redis
  there). Locally tasks run eagerly. The worker's start-up and task registration were checked,
  and the CI `compose` job checks that the worker answers `inspect registered`.
- **Search uses `icontains`** without trigram indexes. That is fine for thousands of customers;
  `pg_trgm` is planned for Milestone 3.
- **Django admin static files** are not served by the production stack. The admin works but is
  unstyled. It is meant only for operators.
- **The frontend bundle is about 530 kB (160 kB gzipped) in one chunk.** Route-level code
  splitting is planned for Milestone 3.
- **Dependency audits in CI are advisory** (they don't fail the build) until Milestone 3.
- **PostgreSQL row-level security** is not used. Isolation is enforced in the application and
  covered by tests. Row-level security is a candidate second layer (ADR-0003).
