"""Service request and estimate operations. See docs/domain-state-machines.md.

Lock order (to avoid deadlocks): service request, then estimate, then work order.
"""

from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.audit.services import record
from apps.core.errors import AlreadyExists, BusinessRuleViolation, InvalidTransition
from apps.core.models import NumberSequence

from .models import (
    LIVE_ESTIMATE_STATUSES,
    Estimate,
    EstimateDecision,
    EstimateLine,
    EstimateStatus,
    RequestStatus,
    ServiceRequest,
)

# Requests in these states can have estimates worked on.
_ESTIMATABLE = {RequestStatus.OPEN, RequestStatus.ESTIMATING, RequestStatus.APPROVED}


# --- Service requests -------------------------------------------------------------------------


@transaction.atomic
def create_service_request(membership, *, customer, location, **fields) -> ServiceRequest:
    if location.customer_id != customer.pk:
        raise BusinessRuleViolation(
            "The location does not belong to this customer.",
            extra={"fields": {"location": ["Not a location of this customer."]}},
        )
    if customer.is_archived:
        raise BusinessRuleViolation("Archived customers cannot raise new requests.")
    request = ServiceRequest.objects.create(
        organization=membership.organization,
        number=NumberSequence.next(membership.organization, "SR"),
        customer=customer,
        location=location,
        created_by=membership,
        **fields,
    )
    record(membership, "service_request.created", request)
    return request


_EDITABLE_REQUEST_STATES = {RequestStatus.OPEN, RequestStatus.ESTIMATING}


@transaction.atomic
def update_service_request(membership, request: ServiceRequest, **fields) -> ServiceRequest:
    request = _lock_request(membership, request.pk)
    if request.status not in _EDITABLE_REQUEST_STATES:
        raise InvalidTransition(
            f"Only open requests can be edited; {request.reference} is {request.get_status_display().lower()}."
        )
    location = fields.get("location")
    if location is not None and location.customer_id != request.customer_id:
        raise BusinessRuleViolation(
            "The location does not belong to this customer.",
            extra={"fields": {"location": ["Not a location of this customer."]}},
        )
    changed = sorted(k for k, v in fields.items() if getattr(request, k) != v)
    for key, value in fields.items():
        setattr(request, key, value)
    request.save()
    if changed:
        record(membership, "service_request.updated", request, changes={"fields": changed})
    return request


@transaction.atomic
def cancel_service_request(membership, request: ServiceRequest, *, reason: str) -> ServiceRequest:
    request = _lock_request(membership, request.pk)
    if request.status not in _ESTIMATABLE:
        raise InvalidTransition(f"Cannot cancel a request that is {request.get_status_display().lower()}.")
    if not reason.strip():
        raise BusinessRuleViolation("A reason is required.", extra={"fields": {"reason": ["Required."]}})
    previous = request.status
    request.status = RequestStatus.CANCELLED
    request.cancel_reason = reason.strip()
    request.save(update_fields=["status", "cancel_reason", "updated_at"])
    record(
        membership, "service_request.cancelled", request, changes={"from": previous, "reason": request.cancel_reason}
    )
    return request


def _lock_request(membership, pk) -> ServiceRequest:
    return ServiceRequest.objects.select_for_update().get(pk=pk, organization=membership.organization)


def _lock_estimate(membership, pk) -> Estimate:
    estimate = Estimate.objects.select_related("service_request").get(pk=pk, organization=membership.organization)
    # Lock the parent request first (global lock order), then the estimate itself.
    _lock_request(membership, estimate.service_request_id)
    return Estimate.objects.select_for_update().select_related("service_request").get(pk=pk)


# --- Estimates --------------------------------------------------------------------------------


@transaction.atomic
def create_estimate(membership, request: ServiceRequest, *, notes: str = "", tax_rate=None) -> Estimate:
    request = _lock_request(membership, request.pk)
    if request.status not in _ESTIMATABLE:
        raise InvalidTransition(f"Cannot estimate a request that is {request.get_status_display().lower()}.")
    live = Estimate.objects.filter(service_request=request, status__in=LIVE_ESTIMATE_STATUSES).first()
    if live is not None:
        raise AlreadyExists(
            f"{live.reference} is still open for this request. Revise it instead of creating another.",
            extra={"existing_id": str(live.pk)},
        )
    estimate = Estimate.objects.create(
        organization=membership.organization,
        number=NumberSequence.next(membership.organization, "EST"),
        service_request=request,
        tax_rate=membership.organization.default_tax_rate if tax_rate is None else tax_rate,
        notes=notes,
        created_by=membership,
    )
    if request.status == RequestStatus.OPEN:
        request.status = RequestStatus.ESTIMATING
        request.save(update_fields=["status", "updated_at"])
    record(membership, "estimate.created", estimate)
    return estimate


def _require_draft(estimate: Estimate) -> None:
    if estimate.status != EstimateStatus.DRAFT:
        raise InvalidTransition(
            f"{estimate.reference} is {estimate.get_status_display().lower()}; only drafts can be edited. "
            "Create a revision to change it."
        )
    if estimate.service_request.status not in _ESTIMATABLE:
        raise InvalidTransition("The service request is no longer open.")


@transaction.atomic
def update_estimate(membership, estimate: Estimate, **fields) -> Estimate:
    estimate = _lock_estimate(membership, estimate.pk)
    _require_draft(estimate)
    for key, value in fields.items():
        setattr(estimate, key, value)
    estimate.save()
    return estimate


@transaction.atomic
def add_line(membership, estimate: Estimate, **fields) -> EstimateLine:
    estimate = _lock_estimate(membership, estimate.pk)
    _require_draft(estimate)
    position = fields.pop("position", None)
    if position is None:
        position = estimate.lines.count()
    return EstimateLine.objects.create(
        organization=membership.organization, estimate=estimate, position=position, **fields
    )


@transaction.atomic
def update_line(membership, line: EstimateLine, **fields) -> EstimateLine:
    _require_draft(_lock_estimate(membership, line.estimate_id))
    for key, value in fields.items():
        setattr(line, key, value)
    line.save()
    return line


@transaction.atomic
def delete_line(membership, line: EstimateLine) -> None:
    _require_draft(_lock_estimate(membership, line.estimate_id))
    line.delete()


@transaction.atomic
def submit_estimate(membership, estimate: Estimate) -> Estimate:
    estimate = _lock_estimate(membership, estimate.pk)
    _require_draft(estimate)
    if not estimate.lines.exists():
        raise BusinessRuleViolation("Add at least one line before submitting.")
    estimate.status = EstimateStatus.SUBMITTED
    estimate.submitted_at = timezone.now()
    estimate.save(update_fields=["status", "submitted_at"])
    record(membership, "estimate.submitted", estimate, changes={"total": estimate.totals()["total"]})
    return estimate


@transaction.atomic
def withdraw_estimate(membership, estimate: Estimate) -> Estimate:
    estimate = _lock_estimate(membership, estimate.pk)
    if estimate.status != EstimateStatus.SUBMITTED:
        raise InvalidTransition("Only an estimate awaiting approval can be withdrawn.")
    estimate.status = EstimateStatus.DRAFT
    estimate.submitted_at = None
    estimate.save(update_fields=["status", "submitted_at"])
    record(membership, "estimate.withdrawn", estimate)
    return estimate


@transaction.atomic
def decide_estimate(
    membership, estimate: Estimate, *, approve: bool, decided_by_name: str, method: str, reason: str = ""
) -> Estimate:
    estimate = _lock_estimate(membership, estimate.pk)
    if estimate.status != EstimateStatus.SUBMITTED:
        raise InvalidTransition(
            f"Only an estimate awaiting approval can be {'approved' if approve else 'rejected'}; "
            f"{estimate.reference} is {estimate.get_status_display().lower()}."
        )
    if estimate.service_request.status not in _ESTIMATABLE:
        raise InvalidTransition("The service request is no longer open.")
    if not approve and not reason.strip():
        raise BusinessRuleViolation("A reason is required when rejecting.", extra={"fields": {"reason": ["Required."]}})
    total = estimate.totals()["total"]
    decision = EstimateDecision.objects.create(
        organization=membership.organization,
        estimate=estimate,
        outcome=EstimateDecision.Outcome.APPROVED if approve else EstimateDecision.Outcome.REJECTED,
        decided_by_name=decided_by_name.strip(),
        method=method,
        reason=reason.strip(),
        total_at_decision=total,
        recorded_by=membership,
    )
    estimate.status = EstimateStatus.APPROVED if approve else EstimateStatus.REJECTED
    estimate.save(update_fields=["status"])
    if approve:
        request = estimate.service_request
        request.status = RequestStatus.APPROVED
        request.save(update_fields=["status", "updated_at"])
    record(
        membership,
        "estimate.approved" if approve else "estimate.rejected",
        estimate,
        changes={"by": decided_by_name.strip(), "method": method, "total": total, "reason": reason.strip()},
    )
    if estimate.created_by_id != membership.pk:  # tell whoever prepared it, unless they recorded it
        from apps.notifications import services as notifications

        notifications.estimate_decided(estimate, decision)
    return estimate


@transaction.atomic
def revise_estimate(membership, estimate: Estimate) -> Estimate:
    """Supersede an estimate with a new draft version carrying the same lines."""
    estimate = _lock_estimate(membership, estimate.pk)
    if estimate.status not in {EstimateStatus.SUBMITTED, EstimateStatus.REJECTED, EstimateStatus.APPROVED}:
        raise InvalidTransition(
            f"Cannot revise an estimate that is {estimate.get_status_display().lower()}."
            + (" Edit the draft directly." if estimate.status == EstimateStatus.DRAFT else "")
        )
    if hasattr(estimate, "work_order"):
        raise InvalidTransition(f"{estimate.reference} has already become {estimate.work_order.reference}.")
    request = estimate.service_request
    if request.status not in _ESTIMATABLE:
        raise InvalidTransition("The service request is no longer open.")
    if (
        estimate.status == EstimateStatus.REJECTED
        and Estimate.objects.filter(service_request=request, status__in=LIVE_ESTIMATE_STATUSES).exists()
    ):
        raise AlreadyExists("Another estimate for this request is already open.")
    if hasattr(estimate, "next_version"):
        raise InvalidTransition(f"{estimate.reference} has already been revised.")

    was_approved = estimate.status == EstimateStatus.APPROVED
    estimate.status = EstimateStatus.SUPERSEDED  # first, to free the one-live-estimate constraint
    estimate.save(update_fields=["status"])
    revision = Estimate.objects.create(
        organization=membership.organization,
        number=estimate.number,
        version=estimate.version + 1,
        service_request=request,
        previous_version=estimate,
        tax_rate=estimate.tax_rate,
        notes=estimate.notes,
        created_by=membership,
    )
    EstimateLine.objects.bulk_create(
        EstimateLine(
            organization=membership.organization,
            estimate=revision,
            position=line.position,
            kind=line.kind,
            description=line.description,
            quantity=line.quantity,
            unit_price=line.unit_price,
        )
        for line in estimate.lines.all()
    )
    if was_approved:
        request.status = RequestStatus.ESTIMATING
        request.save(update_fields=["status", "updated_at"])
    record(membership, "estimate.revised", estimate, changes={"new_version": revision.version})
    return revision


@transaction.atomic
def convert_to_work_order(membership, estimate: Estimate):
    """Create the work order for an approved estimate. At most one per estimate."""
    from apps.workorders.services import create_work_order_from_estimate

    estimate = _lock_estimate(membership, estimate.pk)
    existing = getattr(estimate, "work_order", None)
    if existing is not None:
        raise AlreadyExists(
            f"{estimate.reference} was already converted to {existing.reference}.",
            extra={"existing_id": str(existing.pk)},
        )
    if estimate.status != EstimateStatus.APPROVED:
        raise InvalidTransition("Only an approved estimate can become a work order.")
    try:
        with transaction.atomic():
            work_order = create_work_order_from_estimate(membership, estimate)
    except IntegrityError as exc:  # concurrent conversion slipped past the lock (should not happen)
        raise AlreadyExists("This estimate was already converted.") from exc
    request = estimate.service_request
    request.status = RequestStatus.CONVERTED
    request.save(update_fields=["status", "updated_at"])
    return work_order
