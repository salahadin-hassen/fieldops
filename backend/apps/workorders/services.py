"""Work-order operations. Every state change goes through `_transition`, which enforces the table
in state.py, writes a WorkOrderTransition and an AuditEvent, all in one transaction.
"""

from datetime import datetime, timedelta

from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.audit.services import record
from apps.core.errors import BusinessRuleViolation, Forbidden, InvalidTransition, ScheduleConflict
from apps.core.models import NumberSequence
from apps.identity.models import Membership, Role
from apps.notifications import services as notifications

from . import state
from .models import (
    ACTIVE_ASSIGNMENT_STATUSES,
    AssignmentRecord,
    LaborEntry,
    MaterialEntry,
    TimeOff,
    WorkNote,
    WorkOrder,
    WorkOrderStatus,
    WorkOrderTransition,
)

MAX_WINDOW = timedelta(days=14)


def create_work_order_from_estimate(membership, estimate) -> WorkOrder:
    """Called by servicedesk.services.convert_to_work_order inside its transaction."""
    request = estimate.service_request
    work_order = WorkOrder.objects.create(
        organization=membership.organization,
        number=NumberSequence.next(membership.organization, "WO"),
        service_request=request,
        estimate=estimate,
        title=request.title,
        description=request.description,
        priority=request.priority,
        created_by=membership,
    )
    record(membership, "work_order.created", work_order, changes={"estimate": estimate.reference})
    return work_order


def _lock(membership, work_order) -> WorkOrder:
    return WorkOrder.objects.select_for_update().get(pk=work_order.pk, organization=membership.organization)


def _check(action: str, work_order: WorkOrder, membership, reason: str = "") -> state.Transition:
    transition = state.TRANSITIONS[action]
    if not state.role_allows(transition, work_order, membership):
        raise Forbidden(f"You are not allowed to {action.replace('_', ' ')} this work order.")
    if work_order.status not in transition.from_states:
        raise InvalidTransition(
            f"Cannot {action.replace('_', ' ')} {work_order.reference}: "
            f"it is {work_order.get_status_display().lower()}.",
            extra={"current_status": work_order.status},
        )
    if transition.reason_required and not reason.strip():
        raise BusinessRuleViolation("A reason is required.", extra={"fields": {"reason": ["Required."]}})
    return transition


def _save_transition(
    membership, work_order: WorkOrder, action: str, from_status: str, reason: str = "", changes=None
) -> WorkOrderTransition:
    work_order.save()
    transition = WorkOrderTransition.objects.create(
        organization=membership.organization,
        work_order=work_order,
        action=action,
        from_status=from_status,
        to_status=work_order.status,
        reason=reason.strip(),
        actor=membership,
    )
    record(
        membership,
        f"work_order.{action}",
        work_order,
        changes={
            "from": from_status,
            "to": work_order.status,
            **({"reason": reason.strip()} if reason.strip() else {}),
            **(changes or {}),
        },
    )
    return transition


def _save_with_conflict_guard(work_order: WorkOrder) -> None:
    """The exclusion constraint is the real guarantee against double-booking (ADR-0005)."""
    try:
        with transaction.atomic():
            work_order.save()
    except IntegrityError as exc:
        if "work_order_no_technician_double_booking" in str(exc):
            raise ScheduleConflict("The technician is already booked for an overlapping time.") from exc
        raise


def _find_conflict(technician: Membership, start: datetime, end: datetime, exclude_pk) -> WorkOrder | None:
    return (
        WorkOrder.objects.filter(
            assigned_technician=technician,
            status__in=ACTIVE_ASSIGNMENT_STATUSES,
            scheduled_start__lt=end,
            scheduled_end__gt=start,
        )
        .exclude(pk=exclude_pk)
        .order_by("scheduled_start")
        .first()
    )


def _check_time_off(technician: Membership, start: datetime, end: datetime) -> None:
    """Time off lives in another table, so no exclusion constraint can span both; callers hold the
    technician's row lock, which serializes this check against concurrent time-off creation."""
    leave = (
        TimeOff.objects.filter(technician=technician, cancelled_at__isnull=True, starts_at__lt=end, ends_at__gt=start)
        .order_by("starts_at")
        .first()
    )
    if leave is not None:
        raise ScheduleConflict(
            f"The technician is off ({leave.reason}) from {leave.starts_at:%Y-%m-%d %H:%M} "
            f"to {leave.ends_at:%Y-%m-%d %H:%M} UTC.",
            code="technician_unavailable",
            extra={"time_off": {"id": str(leave.pk), "reason": leave.reason}},
        )


def _raise_conflict(conflict: WorkOrder) -> None:
    raise ScheduleConflict(
        f"The technician is already booked on {conflict.reference} "
        f"({conflict.scheduled_start:%Y-%m-%d %H:%M}–{conflict.scheduled_end:%H:%M} UTC).",
        extra={"conflicting_work_order": {"id": str(conflict.pk), "reference": conflict.reference}},
    )


@transaction.atomic
def schedule(membership, work_order: WorkOrder, *, start: datetime, end: datetime) -> WorkOrder:
    work_order = _lock(membership, work_order)
    _check("schedule", work_order, membership)
    if end <= start:
        raise BusinessRuleViolation(
            "The end must be after the start.", extra={"fields": {"scheduled_end": ["Must be after the start."]}}
        )
    if end - start > MAX_WINDOW:
        raise BusinessRuleViolation("A scheduled window cannot exceed 14 days.")
    from_status = work_order.status
    if work_order.assigned_technician_id:
        technician = Membership.objects.select_for_update().get(pk=work_order.assigned_technician_id)
        conflict = _find_conflict(technician, start, end, work_order.pk)
        if conflict:
            _raise_conflict(conflict)
        _check_time_off(technician, start, end)
    work_order.scheduled_start, work_order.scheduled_end = start, end
    if work_order.status == WorkOrderStatus.DRAFT:
        work_order.status = WorkOrderStatus.SCHEDULED
    _save_with_conflict_guard(work_order)
    _save_transition(membership, work_order, "schedule", from_status, changes={"start": start, "end": end})
    return work_order


@transaction.atomic
def assign(membership, work_order: WorkOrder, *, technician: Membership) -> WorkOrder:
    work_order = _lock(membership, work_order)
    _check("assign", work_order, membership)
    # Lock the technician's membership row: serializes concurrent assignments for the same person
    # so the friendly pre-check below is reliable; the exclusion constraint backs it up.
    technician = Membership.objects.select_for_update().select_related("user").get(pk=technician.pk)
    if (
        technician.organization_id != membership.organization_id
        or not technician.is_active
        or technician.role != Role.TECHNICIAN
    ):
        raise BusinessRuleViolation(
            "Work can only be assigned to an active technician in this organization.",
            extra={"fields": {"technician": ["Not an active technician."]}},
        )
    if work_order.assigned_technician_id == technician.pk:
        raise InvalidTransition(f"{work_order.reference} is already assigned to {technician.user.full_name}.")
    conflict = _find_conflict(technician, work_order.scheduled_start, work_order.scheduled_end, work_order.pk)
    if conflict:
        _raise_conflict(conflict)
    _check_time_off(technician, work_order.scheduled_start, work_order.scheduled_end)
    from_status = work_order.status
    previous = work_order.assigned_technician
    work_order.assigned_technician = technician
    work_order.status = WorkOrderStatus.ASSIGNED
    _save_with_conflict_guard(work_order)
    assignment = AssignmentRecord.objects.create(
        organization=membership.organization,
        work_order=work_order,
        technician=technician,
        scheduled_start=work_order.scheduled_start,
        scheduled_end=work_order.scheduled_end,
        assigned_by=membership,
    )
    _save_transition(
        membership,
        work_order,
        "assign",
        from_status,
        changes={"technician": technician.user.full_name, "reassigned": previous is not None},
    )
    notifications.work_order_assigned(work_order, technician, assignment.pk)
    if previous is not None:
        notifications.work_order_unassigned(work_order, previous, assignment.pk)
    return work_order


@transaction.atomic
def unassign(membership, work_order: WorkOrder) -> WorkOrder:
    work_order = _lock(membership, work_order)
    _check("unassign", work_order, membership)
    from_status = work_order.status
    previous = work_order.assigned_technician
    work_order.assigned_technician = None
    work_order.status = WorkOrderStatus.SCHEDULED
    work_order.save()
    assignment = AssignmentRecord.objects.create(
        organization=membership.organization,
        work_order=work_order,
        technician=None,
        scheduled_start=work_order.scheduled_start,
        scheduled_end=work_order.scheduled_end,
        assigned_by=membership,
    )
    _save_transition(membership, work_order, "unassign", from_status)
    notifications.work_order_unassigned(work_order, previous, assignment.pk)
    return work_order


@transaction.atomic
def perform(
    membership, work_order: WorkOrder, action: str, *, reason: str = "", completion_notes: str = ""
) -> WorkOrder:
    """Simple lifecycle actions: start, pause, resume, submit, request_rework, approve, close, cancel."""
    if action not in {"start", "pause", "resume", "submit", "request_rework", "approve", "close", "cancel"}:
        raise ValueError(action)
    work_order = _lock(membership, work_order)
    transition = _check(action, work_order, membership, reason)
    from_status = work_order.status
    now = timezone.now()

    if action == "start" and work_order.started_at is None:
        work_order.started_at = now
    elif action == "submit":
        if not completion_notes.strip():
            raise BusinessRuleViolation(
                "Describe the work done before submitting.", extra={"fields": {"completion_notes": ["Required."]}}
            )
        if not work_order.labor_entries.exists():
            raise BusinessRuleViolation("Record the labor time before submitting.")
        work_order.completion_notes = completion_notes.strip()
        work_order.submitted_at = now
    elif action == "approve":
        work_order.completed_at = now
    elif action == "close":
        _require_paid_invoice(work_order)
    elif action == "cancel":
        work_order.cancel_reason = reason.strip()

    work_order.status = transition.to_state
    history = _save_transition(membership, work_order, action, from_status, reason)
    if action == "submit":
        notifications.work_order_ready_for_review(work_order, history.pk)
    elif action == "request_rework":
        notifications.work_order_rework(work_order, history.pk, reason.strip())
    elif action == "cancel" and work_order.assigned_technician_id:
        notifications.work_order_unassigned(work_order, work_order.assigned_technician, history.pk)
    return work_order


def _require_paid_invoice(work_order: WorkOrder) -> None:
    from apps.billing.models import InvoiceStatus

    invoice = work_order.invoices.exclude(status=InvoiceStatus.VOID).first()
    if invoice is None or invoice.status != InvoiceStatus.PAID:
        state_text = (
            "has no invoice" if invoice is None else f"has {invoice.reference} {invoice.get_status_display().lower()}"
        )
        raise InvalidTransition(
            f"A job can be closed only once its invoice is paid; {work_order.reference} {state_text}."
        )


# --- Recording work ---------------------------------------------------------------------------


def _require_recordable(membership, work_order: WorkOrder) -> WorkOrder:
    work_order = _lock(membership, work_order)
    if not state.is_assignee(work_order, membership):
        raise Forbidden("Only the assigned technician can record work on this job.")
    if work_order.status not in state.RECORDING_STATES:
        raise InvalidTransition("Work can only be recorded while the job is in progress or on hold.")
    return work_order


@transaction.atomic
def add_labor(membership, work_order: WorkOrder, **fields) -> LaborEntry:
    work_order = _require_recordable(membership, work_order)
    if fields["work_date"] > timezone.localdate() + timedelta(days=1):
        raise BusinessRuleViolation(
            "Labor cannot be recorded for a future date.", extra={"fields": {"work_date": ["In the future."]}}
        )
    entry = LaborEntry.objects.create(
        organization=membership.organization, work_order=work_order, technician=membership, **fields
    )
    record(membership, "work_order.labor_recorded", work_order, changes={"hours": entry.hours})
    return entry


@transaction.atomic
def add_material(membership, work_order: WorkOrder, **fields) -> MaterialEntry:
    work_order = _require_recordable(membership, work_order)
    entry = MaterialEntry.objects.create(
        organization=membership.organization, work_order=work_order, recorded_by=membership, **fields
    )
    record(
        membership,
        "work_order.material_recorded",
        work_order,
        changes={"description": entry.description, "quantity": entry.quantity},
    )
    return entry


@transaction.atomic
def add_note(membership, work_order: WorkOrder, *, body: str) -> WorkNote:
    work_order = _lock(membership, work_order)
    if not state.can_add_note(work_order, membership):
        if work_order.status not in state.NOTE_STATES:
            raise InvalidTransition("Notes cannot be added to a closed or cancelled work order.")
        raise Forbidden("Only managers and the assigned technician can add notes.")
    return WorkNote.objects.create(
        organization=membership.organization, work_order=work_order, author=membership, body=body.strip()
    )


# --- Availability -------------------------------------------------------------------------------


@transaction.atomic
def add_time_off(membership, *, technician: Membership, starts_at: datetime, ends_at: datetime, reason: str) -> TimeOff:
    technician = (
        Membership.objects.select_for_update()
        .select_related("user")
        .get(pk=technician.pk, organization=membership.organization)
    )
    clash = (
        WorkOrder.objects.filter(
            assigned_technician=technician,
            status__in=ACTIVE_ASSIGNMENT_STATUSES,
            scheduled_start__lt=ends_at,
            scheduled_end__gt=starts_at,
        )
        .order_by("scheduled_start")
        .first()
    )
    if clash is not None:
        raise ScheduleConflict(
            f"{technician.user.full_name} is booked on {clash.reference} during that time. Reassign it first.",
            extra={"conflicting_work_order": {"id": str(clash.pk), "reference": clash.reference}},
        )
    try:
        with transaction.atomic():
            leave = TimeOff.objects.create(
                organization=membership.organization,
                technician=technician,
                starts_at=starts_at,
                ends_at=ends_at,
                reason=reason.strip(),
                created_by=membership,
            )
    except IntegrityError as exc:
        if "time_off_no_overlap_per_technician" in str(exc):
            raise ScheduleConflict("This overlaps time off already recorded for the technician.") from exc
        raise
    record(
        membership,
        "time_off.added",
        leave,
        label=technician.user.full_name,
        changes={"starts_at": starts_at, "ends_at": ends_at, "reason": leave.reason},
    )
    return leave


@transaction.atomic
def cancel_time_off(membership, leave: TimeOff) -> TimeOff:
    leave = TimeOff.objects.select_for_update().get(pk=leave.pk, organization=membership.organization)
    if leave.cancelled_at is not None:
        raise InvalidTransition("This time off is already cancelled.")
    leave.cancelled_at = timezone.now()
    leave.save(update_fields=["cancelled_at"])
    record(membership, "time_off.cancelled", leave, label=leave.technician.user.full_name)
    return leave
