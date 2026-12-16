"""Declarative work-order lifecycle (docs/domain-state-machines.md, ADR-0004).

This table is the single source of truth: services enforce it, and the API derives
`allowed_actions` from it so the UI never re-implements the rules.
"""

from dataclasses import dataclass

from apps.identity.models import Role

from .models import WorkOrderStatus as S

MANAGERS = frozenset({Role.OWNER, Role.MANAGER})
TECHNICIANS = frozenset({Role.TECHNICIAN})


@dataclass(frozen=True)
class Transition:
    from_states: frozenset
    to_state: str | None  # None = status unchanged (reschedule / reassign)
    roles: frozenset
    assignee_only: bool = False  # technicians may act only on their own jobs
    reason_required: bool = False


TRANSITIONS: dict[str, Transition] = {
    "schedule": Transition(frozenset({S.DRAFT, S.SCHEDULED, S.ASSIGNED}), S.SCHEDULED, MANAGERS),
    "assign": Transition(frozenset({S.SCHEDULED, S.ASSIGNED}), S.ASSIGNED, MANAGERS),
    "unassign": Transition(frozenset({S.ASSIGNED}), S.SCHEDULED, MANAGERS),
    "start": Transition(frozenset({S.ASSIGNED}), S.IN_PROGRESS, TECHNICIANS, assignee_only=True),
    "pause": Transition(
        frozenset({S.IN_PROGRESS}), S.ON_HOLD, MANAGERS | TECHNICIANS, assignee_only=True, reason_required=True
    ),
    "resume": Transition(frozenset({S.ON_HOLD}), S.IN_PROGRESS, TECHNICIANS, assignee_only=True),
    "submit": Transition(frozenset({S.IN_PROGRESS}), S.AWAITING_REVIEW, TECHNICIANS, assignee_only=True),
    "request_rework": Transition(frozenset({S.AWAITING_REVIEW}), S.IN_PROGRESS, MANAGERS, reason_required=True),
    "approve": Transition(frozenset({S.AWAITING_REVIEW}), S.COMPLETED, MANAGERS),
    "close": Transition(frozenset({S.COMPLETED}), S.CLOSED, MANAGERS),
    "cancel": Transition(
        frozenset({S.DRAFT, S.SCHEDULED, S.ASSIGNED, S.ON_HOLD}), S.CANCELLED, MANAGERS, reason_required=True
    ),
}

# Recording work is allowed only while the job is underway, and only by the assignee.
RECORDING_STATES = frozenset({S.IN_PROGRESS, S.ON_HOLD})
# Notes can be added at any point before the job is finished with.
NOTE_STATES = frozenset(set(S.values) - {S.CLOSED, S.CANCELLED})


def is_assignee(work_order, membership) -> bool:
    return work_order.assigned_technician_id is not None and work_order.assigned_technician_id == membership.pk


def role_allows(transition: Transition, work_order, membership) -> bool:
    if membership.role not in transition.roles:
        return False
    # Managers are never "assignees" (only technicians can be assigned), so assignee_only
    # binds technicians to their own jobs while still letting managers use shared actions.
    if transition.assignee_only and membership.role == Role.TECHNICIAN:
        return is_assignee(work_order, membership)
    return True


def allowed_actions(work_order, membership) -> list[str]:
    return [
        name
        for name, transition in TRANSITIONS.items()
        if work_order.status in transition.from_states and role_allows(transition, work_order, membership)
    ]


def can_record_work(work_order, membership) -> bool:
    return work_order.status in RECORDING_STATES and is_assignee(work_order, membership)


def can_add_note(work_order, membership) -> bool:
    if work_order.status not in NOTE_STATES:
        return False
    return membership.role in MANAGERS or is_assignee(work_order, membership)
