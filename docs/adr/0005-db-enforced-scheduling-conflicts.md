# ADR-0005: Prevent double-booking with a PostgreSQL exclusion constraint

Status: accepted

## Context
Two dispatchers can assign the same technician to overlapping jobs at the same moment. A
check-then-insert in application code races.

## Decision
Add `EXCLUDE USING gist (assigned_technician_id WITH =, tstzrange(scheduled_start, scheduled_end, '[)') WITH &&)
WHERE status IN ('assigned','in_progress','on_hold')`, which requires `btree_gist`. Services
still run a friendly pre-check that names the conflicting work order. The constraint is the
guarantee, and its `IntegrityError` becomes `409 schedule_conflict`.

## Consequences
- The database must be PostgreSQL. SQLite is not supported, even for tests.
- Back-to-back jobs (one ending at 10:00 and the next starting at 10:00) are allowed, because the range is half-open.
