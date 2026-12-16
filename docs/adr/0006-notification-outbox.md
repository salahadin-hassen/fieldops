# ADR-0006: Notifications through a transactional outbox, delivered by Celery

Status: accepted (implementation in Milestone 2)

## Decision
A business operation inserts `Notification(status=pending)` rows in its own transaction and
calls `transaction.on_commit(lambda: deliver.delay(id))`. The `deliver` task locks the row
(`FOR UPDATE SKIP LOCKED`). If the row is still pending, the task sends it and marks it `sent`.
On error it increments `attempts`, stores the error and retries with backoff. After N attempts
it marks the row `failed`, which is the dead-letter state, and the row stays visible in the UI
for manual retry. A periodic sweep re-enqueues rows left `pending` because Redis was down at
commit time.

## Consequences
- Retries repeat only the *delivery*, never the business operation.
- Redis being down cannot lose a notification or break a request.
- Local development and tests don't need Redis: tasks run eagerly, or the sweep runs on demand.
