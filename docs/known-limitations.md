# Known limitations (through Milestone 3, plus Milestone 4 so far)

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
- **The schedule board shows one day, 06:00–20:00.** Work outside those hours is clamped to the
  edge. There is no drag-and-drop dispatching: scheduling and assignment happen on the work order.
- **No customer portal.** Staff record customer approvals and note who approved and how.
- **Invitations need email for the best experience.** Without an approved email provider, the
  default backend only prints emails, so owners share the invite link that is shown once after
  inviting. A person who already has an account must sign in to accept, not sign up again.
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
- **The live instance runs on one personal machine** through a Cloudflare Tunnel. It is down when
  that machine sleeps or is offline. It has no Redis and no Celery worker: tasks run inline, the
  cache is a PostgreSQL table, and systemd timers stand in for beat. It shares the development
  PostgreSQL cluster, and email is disabled.
- **The Docker/Compose/VM path has never run.** Real nginx was only parsed; Caddy with Let's
  Encrypt was not run.
- **Off-site backups depend on one passphrase and on Wrangler's sign-in.** The live instance
  copies an encrypted dump to Workers KV nightly. If the passphrase is lost along with this
  machine, the copies cannot be read; if Wrangler's sign-in lapses, the upload fails (visible as a
  failed `fieldops-backup` unit). On a VM, `scripts/backup-db.sh` must be scheduled.
- **Single VM, no high availability.** One database, no replica, no point-in-time recovery: data
  since the last backup can be lost if the disk fails.
- **Search is substring matching** (trigram-indexed), not ranked or typo-tolerant.
- **Django admin static files** are not served by the production stack. The admin works but is
  unstyled. It is meant only for operators.
- **The first page load is about 160 kB gzipped**, mostly React, the router and zod. Screens
  load as separate chunks on first visit.
- **PostgreSQL row-level security** is not used. Isolation is enforced in the application and
  covered by tests. Row-level security is a candidate second layer (ADR-0003).
- **The per-account login limit can be used to lock someone out** for 15 minutes by failing on
  purpose. This is the usual trade-off; there is no CAPTCHA or email unlock.
- **Org time zone is still not used for display.** Times show in the browser's time zone.
