import uuid

from django.contrib.postgres.constraints import ExclusionConstraint
from django.contrib.postgres.fields import RangeOperators
from django.db import models
from django.db.models import Func, Q

from apps.servicedesk.models import Priority


class TsTzRange(Func):
    function = "TSTZRANGE"
    output_field = models.Field()  # only used inside the exclusion constraint


class WorkOrderStatus(models.TextChoices):
    DRAFT = "draft", "Draft"
    SCHEDULED = "scheduled", "Scheduled"
    ASSIGNED = "assigned", "Assigned"
    IN_PROGRESS = "in_progress", "In progress"
    ON_HOLD = "on_hold", "On hold"
    AWAITING_REVIEW = "awaiting_review", "Awaiting review"
    COMPLETED = "completed", "Completed"
    CLOSED = "closed", "Closed"
    CANCELLED = "cancelled", "Cancelled"


# A technician is "busy" for the scheduled window while a job is in one of these states.
ACTIVE_ASSIGNMENT_STATUSES = [WorkOrderStatus.ASSIGNED, WorkOrderStatus.IN_PROGRESS, WorkOrderStatus.ON_HOLD]
# From "assigned" onwards a job must have a technician and a window.
REQUIRES_ASSIGNEE = [
    WorkOrderStatus.ASSIGNED,
    WorkOrderStatus.IN_PROGRESS,
    WorkOrderStatus.ON_HOLD,
    WorkOrderStatus.AWAITING_REVIEW,
    WorkOrderStatus.COMPLETED,
    WorkOrderStatus.CLOSED,
]


class WorkOrder(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey("identity.Organization", on_delete=models.PROTECT, related_name="+")
    number = models.PositiveIntegerField()
    service_request = models.ForeignKey(
        "servicedesk.ServiceRequest", on_delete=models.PROTECT, related_name="work_orders"
    )
    estimate = models.OneToOneField(
        "servicedesk.Estimate", null=True, blank=True, on_delete=models.PROTECT, related_name="work_order"
    )
    title = models.CharField(max_length=150)
    description = models.TextField(blank=True, help_text="Instructions for the technician.")
    priority = models.CharField(max_length=10, choices=Priority.choices, default=Priority.NORMAL)
    status = models.CharField(max_length=16, choices=WorkOrderStatus.choices, default=WorkOrderStatus.DRAFT)
    assigned_technician = models.ForeignKey(
        "identity.Membership", null=True, blank=True, on_delete=models.PROTECT, related_name="assigned_work_orders"
    )
    scheduled_start = models.DateTimeField(null=True, blank=True)
    scheduled_end = models.DateTimeField(null=True, blank=True)
    started_at = models.DateTimeField(null=True, blank=True)
    submitted_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    completion_notes = models.TextField(blank=True)
    cancel_reason = models.TextField(blank=True)
    created_by = models.ForeignKey("identity.Membership", on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["scheduled_start", "-created_at"]
        constraints = [
            models.UniqueConstraint(fields=["organization", "number"], name="uniq_work_order_number_per_org"),
            models.CheckConstraint(condition=Q(status__in=WorkOrderStatus.values), name="work_order_status_valid"),
            models.CheckConstraint(
                condition=(Q(scheduled_start__isnull=True) & Q(scheduled_end__isnull=True))
                | (
                    Q(scheduled_start__isnull=False)
                    & Q(scheduled_end__isnull=False)
                    & Q(scheduled_end__gt=models.F("scheduled_start"))
                ),
                name="work_order_schedule_window_valid",
            ),
            models.CheckConstraint(
                condition=~Q(status__in=REQUIRES_ASSIGNEE)
                | (Q(assigned_technician__isnull=False) & Q(scheduled_start__isnull=False)),
                name="work_order_assigned_states_need_technician",
            ),
            ExclusionConstraint(
                name="work_order_no_technician_double_booking",
                expressions=[
                    ("assigned_technician", RangeOperators.EQUAL),
                    (TsTzRange("scheduled_start", "scheduled_end", models.Value("[)")), RangeOperators.OVERLAPS),
                ],
                condition=Q(status__in=ACTIVE_ASSIGNMENT_STATUSES),
            ),
        ]
        indexes = [
            models.Index(fields=["organization", "status"]),
            models.Index(fields=["organization", "assigned_technician", "scheduled_start"]),
        ]

    def __str__(self) -> str:
        return self.reference

    @property
    def reference(self) -> str:
        return f"WO-{self.number}"


class WorkOrderTransition(models.Model):
    """Status history. Written by the state machine in the same transaction as the change."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey("identity.Organization", on_delete=models.PROTECT, related_name="+")
    work_order = models.ForeignKey(WorkOrder, on_delete=models.PROTECT, related_name="transitions")
    action = models.CharField(max_length=32)
    from_status = models.CharField(max_length=16, choices=WorkOrderStatus.choices)
    to_status = models.CharField(max_length=16, choices=WorkOrderStatus.choices)
    reason = models.TextField(blank=True)
    actor = models.ForeignKey("identity.Membership", on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at"]
        indexes = [models.Index(fields=["work_order", "created_at"])]

    def __str__(self) -> str:
        return f"{self.action}: {self.from_status} -> {self.to_status}"


class AssignmentRecord(models.Model):
    """History of who was assigned when, including unassignments (technician = null)."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey("identity.Organization", on_delete=models.PROTECT, related_name="+")
    work_order = models.ForeignKey(WorkOrder, on_delete=models.PROTECT, related_name="assignment_history")
    technician = models.ForeignKey("identity.Membership", null=True, on_delete=models.PROTECT, related_name="+")
    scheduled_start = models.DateTimeField(null=True)
    scheduled_end = models.DateTimeField(null=True)
    assigned_by = models.ForeignKey("identity.Membership", on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at"]

    def __str__(self) -> str:
        return f"assignment {self.technician_id or 'none'}"


class LaborEntry(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey("identity.Organization", on_delete=models.PROTECT, related_name="+")
    work_order = models.ForeignKey(WorkOrder, on_delete=models.PROTECT, related_name="labor_entries")
    technician = models.ForeignKey("identity.Membership", on_delete=models.PROTECT, related_name="+")
    work_date = models.DateField()
    hours = models.DecimalField(max_digits=5, decimal_places=2)
    description = models.CharField(max_length=200)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["work_date", "created_at"]
        constraints = [
            models.CheckConstraint(condition=Q(hours__gt=0) & Q(hours__lte=24), name="labor_hours_range"),
        ]

    def __str__(self) -> str:
        return f"{self.hours}h on {self.work_date}"


class MaterialEntry(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey("identity.Organization", on_delete=models.PROTECT, related_name="+")
    work_order = models.ForeignKey(WorkOrder, on_delete=models.PROTECT, related_name="material_entries")
    recorded_by = models.ForeignKey("identity.Membership", on_delete=models.PROTECT, related_name="+")
    description = models.CharField(max_length=200)
    quantity = models.DecimalField(max_digits=10, decimal_places=2)
    unit = models.CharField(max_length=20, default="ea")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at"]
        constraints = [models.CheckConstraint(condition=Q(quantity__gt=0), name="material_quantity_positive")]

    def __str__(self) -> str:
        return f"{self.description} x{self.quantity}"


class WorkNote(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey("identity.Organization", on_delete=models.PROTECT, related_name="+")
    work_order = models.ForeignKey(WorkOrder, on_delete=models.PROTECT, related_name="notes")
    author = models.ForeignKey("identity.Membership", on_delete=models.PROTECT, related_name="+")
    body = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at"]

    def __str__(self) -> str:
        return self.body[:40]


class TimeOff(models.Model):
    """A period when a technician cannot be assigned work (leave, training, sick day)."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey("identity.Organization", on_delete=models.PROTECT, related_name="+")
    technician = models.ForeignKey("identity.Membership", on_delete=models.PROTECT, related_name="time_off")
    starts_at = models.DateTimeField()
    ends_at = models.DateTimeField()
    reason = models.CharField(max_length=150)
    created_by = models.ForeignKey("identity.Membership", on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    cancelled_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["starts_at"]
        constraints = [
            models.CheckConstraint(condition=Q(ends_at__gt=models.F("starts_at")), name="time_off_window_valid"),
            ExclusionConstraint(
                name="time_off_no_overlap_per_technician",
                expressions=[
                    ("technician", RangeOperators.EQUAL),
                    (TsTzRange("starts_at", "ends_at", models.Value("[)")), RangeOperators.OVERLAPS),
                ],
                condition=Q(cancelled_at__isnull=True),
            ),
        ]
        indexes = [models.Index(fields=["organization", "technician", "starts_at"])]

    def __str__(self) -> str:
        return f"time off {self.starts_at:%Y-%m-%d}"
