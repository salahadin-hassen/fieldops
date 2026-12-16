# Domain state machines

All transitions are implemented as named actions in the backend services
(`apps/*/services.py`). The tables are defined in code in `apps/workorders/state.py` and
`apps/servicedesk/state.py`. Clients never write a `status` field directly. A serializer field
called `status` is always read-only.

Every transition:

1. locks the row (`SELECT … FOR UPDATE`) inside a transaction,
2. checks that the current state allows the action, raising `409 invalid_transition` if not,
3. checks role and relationship rules, raising `403 permission_denied` if they fail,
4. applies the side effects,
5. writes a transition record (for work orders) and an audit event in the same transaction.

## Service request

```mermaid
stateDiagram-v2
    [*] --> open
    open --> estimating: first estimate created
    estimating --> approved: an estimate is approved
    approved --> estimating: approved estimate revised
    approved --> converted: work order created
    open --> cancelled: cancel (reason)
    estimating --> cancelled: cancel (reason)
    approved --> cancelled: cancel (reason)
```

`converted` and `cancelled` are terminal states. The request's status follows its estimates
automatically, so the user never sets it by hand.

## Estimate

```mermaid
stateDiagram-v2
    [*] --> draft
    draft --> submitted: submit (needs ≥1 line)
    submitted --> approved: approve (approver name + method)
    submitted --> rejected: reject (reason)
    submitted --> draft: withdraw
    submitted --> superseded: revise
    rejected --> superseded: revise
    approved --> superseded: revise (only if no work order yet)
```

- Lines can be edited **only in `draft`**. An approved estimate is immutable.
- `revise` (from `submitted`, `rejected` or `approved`; a draft is simply edited) copies the lines into a new estimate (version N+1, in `draft`) and marks the old one
  `superseded`. Both changes happen in one transaction.
- The database allows at most one *live* estimate (draft, submitted or approved) per request.
  This is a partial unique constraint, `uniq_live_estimate_per_request`.
- An approval stores an `EstimateDecision` row recording the approving customer contact, the
  method (in person, phone, email or signed document), the staff member who recorded it and a
  timestamp. Rejections are stored the same way. These rows are never updated.
- An estimate that already has a work order cannot be revised. The work order owns the job from then on.

## Work order

```mermaid
stateDiagram-v2
    [*] --> draft: convert approved estimate
    draft --> scheduled: schedule(start, end)
    scheduled --> scheduled: schedule (reschedule)
    scheduled --> assigned: assign(technician)
    assigned --> assigned: assign (reassign) / schedule (reschedule)
    assigned --> scheduled: unassign
    assigned --> in_progress: start  [assignee]
    in_progress --> on_hold: pause(reason)  [assignee, manager]
    on_hold --> in_progress: resume  [assignee]
    in_progress --> awaiting_review: submit(completion notes)  [assignee]
    awaiting_review --> in_progress: request_rework(reason)  [manager]
    awaiting_review --> completed: approve  [manager]
    completed --> closed: close  [manager]
    draft --> cancelled: cancel(reason)  [manager]
    scheduled --> cancelled: cancel(reason)
    assigned --> cancelled: cancel(reason)
    on_hold --> cancelled: cancel(reason)
```

"Manager" means owner or manager. "Assignee" means the technician currently assigned. Managers
**cannot** start or submit work on a technician's behalf, which keeps the record of who did the
work accurate.

### Invariants enforced by the database

| Invariant | Mechanism |
|---|---|
| One work order per estimate | `WorkOrder.estimate` is a `OneToOneField` |
| `scheduled_end > scheduled_start`, both set or both null | `CHECK` constraint |
| Statuses from `assigned` onwards require a technician and a schedule | `CHECK` constraint |
| A technician cannot hold two overlapping *active* jobs (`assigned`, `in_progress`, `on_hold`) | PostgreSQL `EXCLUDE USING gist` on `(technician, tstzrange(start, end))` |
| Per-organization numbers are unique | `UNIQUE (organization, number)` |

The application also checks for conflicts before writing so it can return a helpful message. The
exclusion constraint is the guarantee: if two concurrent assignments race, one of them fails with
`409 schedule_conflict`. Labor and materials can be recorded only while the job is `in_progress`
or `on_hold`, and only by the assignee.

### Milestone 2 change

`close` will require the work order's invoice to be fully paid.
