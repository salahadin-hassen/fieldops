# ADR-0009: Idempotency-Key for operations that must not be repeated

Status: accepted (Milestone 2)

## Context
Recording a payment is the one operation where a duplicate causes real damage: the books show
money that was never received. Duplicates come from double-clicks, from a flaky mobile
connection retrying a POST whose response was lost, and from users pressing "try again".
State-machine transitions are already safe to repeat, because a second `start` is a 409. A
payment is not, since two identical payments are both valid on their own.

## Decision
`POST /orgs/{slug}/invoices/{id}/payments/` requires an `Idempotency-Key` header of 8–100
characters from `[A-Za-z0-9_\-:.]`. `apps/core/idempotency.py` handles it as follows:

1. It looks up `(organization, user, key)`. If a stored response exists and the request hash
   (method, path and canonical JSON body) matches, it **replays** that response with
   `Idempotent-Replayed: true`. If the hash or endpoint differs, it returns **422
   `idempotency_key_reused`**.
2. Otherwise it inserts the record and runs the operation **in the same transaction**. The
   unique index on `(organization, user, key)` makes a concurrent duplicate block on the
   insert, then fail with IntegrityError once the first commits. The loser replays the
   winner's stored response. Exactly one payment row is written; a threaded test covers this.
3. Only **2xx** responses are stored. If the operation fails (validation, 409), the
   transaction rolls back, the key is not stored, and the client may fix the input and retry
   with the same key.

Keys are scoped per user and per organization, so one user's key can never replay another
user's response. The client (`InvoiceDetail`) generates a key with `crypto.randomUUID()` when
the payment form opens. It reuses that key for every retry of that submission and creates a
new one only after a success.

## Consequences
- Double submission is safe whatever the client does, which matters on bad mobile connections.
- Records are kept indefinitely. A periodic purge (for example older than 30 days) is a
  documented follow-up and is not yet implemented.
- The same helper can wrap other non-repeatable POSTs later. It is not applied to state
  transitions, which are already guarded by the state machine.
