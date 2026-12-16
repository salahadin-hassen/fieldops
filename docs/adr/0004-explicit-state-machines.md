# ADR-0004: Lifecycle changes are named actions validated by a server-side state machine

Status: accepted

## Decision
Statuses are read-only in every serializer. Each transition is a `POST /…/{id}/{action}/`
endpoint that calls a service function. The function locks the row, checks a declarative
transition table (from-states, to-state, allowed roles, assignee requirement), applies side
effects, and writes a `WorkOrderTransition` row and an `AuditEvent` row in the same transaction.

## Consequences
- An invalid transition returns `409 invalid_transition`. Replaying a request is harmless,
  because the second attempt fails the from-state check.
- The transition table is the single source of truth. The API exposes `allowed_actions` per work
  order for the current user, so the UI shows only valid buttons without duplicating the rules.
