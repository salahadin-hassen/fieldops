import uuid
from decimal import Decimal

from django.db import models
from django.db.models import Q

from apps.core.indexes import trigram

from .money import money


class Priority(models.TextChoices):
    LOW = "low", "Low"
    NORMAL = "normal", "Normal"
    HIGH = "high", "High"
    URGENT = "urgent", "Urgent"


class ServiceCategory(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey("identity.Organization", on_delete=models.PROTECT, related_name="+")
    name = models.CharField(max_length=80)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name"]
        constraints = [models.UniqueConstraint(fields=["organization", "name"], name="uniq_category_per_org")]

    def __str__(self) -> str:
        return self.name


class RequestStatus(models.TextChoices):
    OPEN = "open", "Open"
    ESTIMATING = "estimating", "Estimating"
    APPROVED = "approved", "Estimate approved"
    CONVERTED = "converted", "Converted to work order"
    CANCELLED = "cancelled", "Cancelled"


class ServiceRequest(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey("identity.Organization", on_delete=models.PROTECT, related_name="+")
    number = models.PositiveIntegerField()
    customer = models.ForeignKey("customers.Customer", on_delete=models.PROTECT, related_name="service_requests")
    location = models.ForeignKey("customers.ServiceLocation", on_delete=models.PROTECT, related_name="+")
    category = models.ForeignKey(ServiceCategory, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    title = models.CharField(max_length=150)
    description = models.TextField(help_text="The problem as reported by the customer.")
    priority = models.CharField(max_length=10, choices=Priority.choices, default=Priority.NORMAL)
    status = models.CharField(max_length=12, choices=RequestStatus.choices, default=RequestStatus.OPEN)
    owner = models.ForeignKey(
        "identity.Membership",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="+",
        help_text="Staff member responsible for moving the request forward.",
    )
    cancel_reason = models.TextField(blank=True)
    created_by = models.ForeignKey("identity.Membership", on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(fields=["organization", "number"], name="uniq_request_number_per_org"),
            models.CheckConstraint(condition=Q(status__in=RequestStatus.values), name="request_status_valid"),
            models.CheckConstraint(condition=Q(priority__in=Priority.values), name="request_priority_valid"),
        ]
        indexes = [
            models.Index(fields=["organization", "status", "-created_at"]),
            models.Index(fields=["organization", "customer"]),
            trigram("title", "request_title_trgm"),
        ]

    def __str__(self) -> str:
        return self.reference

    @property
    def reference(self) -> str:
        return f"SR-{self.number}"


class EstimateStatus(models.TextChoices):
    DRAFT = "draft", "Draft"
    SUBMITTED = "submitted", "Awaiting approval"
    APPROVED = "approved", "Approved"
    REJECTED = "rejected", "Rejected"
    SUPERSEDED = "superseded", "Superseded"


LIVE_ESTIMATE_STATUSES = [EstimateStatus.DRAFT, EstimateStatus.SUBMITTED, EstimateStatus.APPROVED]


class Estimate(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey("identity.Organization", on_delete=models.PROTECT, related_name="+")
    number = models.PositiveIntegerField(help_text="Shared by all versions of the same estimate.")
    version = models.PositiveSmallIntegerField(default=1)
    service_request = models.ForeignKey(ServiceRequest, on_delete=models.PROTECT, related_name="estimates")
    previous_version = models.OneToOneField(
        "self", null=True, blank=True, on_delete=models.PROTECT, related_name="next_version"
    )
    status = models.CharField(max_length=12, choices=EstimateStatus.choices, default=EstimateStatus.DRAFT)
    tax_rate = models.DecimalField(max_digits=5, decimal_places=2, default=0, help_text="Percent.")
    notes = models.TextField(blank=True, help_text="Shown to the customer: scope, exclusions, validity.")
    created_by = models.ForeignKey("identity.Membership", on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    submitted_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(fields=["organization", "number", "version"], name="uniq_estimate_number_version"),
            models.UniqueConstraint(
                fields=["service_request"],
                condition=Q(status__in=LIVE_ESTIMATE_STATUSES),
                name="uniq_live_estimate_per_request",
            ),
            models.CheckConstraint(condition=Q(status__in=EstimateStatus.values), name="estimate_status_valid"),
            models.CheckConstraint(condition=Q(tax_rate__gte=0) & Q(tax_rate__lte=100), name="estimate_tax_rate_range"),
        ]
        indexes = [models.Index(fields=["organization", "status"])]

    def __str__(self) -> str:
        return self.reference

    @property
    def reference(self) -> str:
        return f"EST-{self.number}" + (f" v{self.version}" if self.version > 1 else "")

    def totals(self) -> dict[str, Decimal]:
        """Computed from lines (authoritative); lines are frozen outside draft so this cannot drift."""
        lines = list(self.lines.all())
        labor = sum((line.total for line in lines if line.kind == LineKind.LABOR), Decimal("0"))
        materials = sum((line.total for line in lines if line.kind == LineKind.MATERIAL), Decimal("0"))
        subtotal = money(labor + materials)
        tax = money(subtotal * self.tax_rate / Decimal("100"))
        return {
            "labor": money(labor),
            "materials": money(materials),
            "subtotal": subtotal,
            "tax": tax,
            "total": money(subtotal + tax),
        }


class LineKind(models.TextChoices):
    LABOR = "labor", "Labor"
    MATERIAL = "material", "Material"


class EstimateLine(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey("identity.Organization", on_delete=models.PROTECT, related_name="+")
    estimate = models.ForeignKey(Estimate, on_delete=models.CASCADE, related_name="lines")
    position = models.PositiveSmallIntegerField(default=0)
    kind = models.CharField(max_length=10, choices=LineKind.choices)
    description = models.CharField(max_length=200)
    quantity = models.DecimalField(max_digits=10, decimal_places=2, help_text="Hours for labor, units for materials.")
    unit_price = models.DecimalField(max_digits=12, decimal_places=2)

    class Meta:
        ordering = ["position", "id"]
        constraints = [
            models.CheckConstraint(condition=Q(quantity__gt=0), name="estimate_line_quantity_positive"),
            models.CheckConstraint(condition=Q(unit_price__gte=0), name="estimate_line_price_non_negative"),
            models.CheckConstraint(condition=Q(kind__in=LineKind.values), name="estimate_line_kind_valid"),
        ]

    def __str__(self) -> str:
        return f"{self.description} x{self.quantity}"

    @property
    def total(self) -> Decimal:
        return money(self.quantity * self.unit_price)


class ApprovalMethod(models.TextChoices):
    IN_PERSON = "in_person", "In person"
    PHONE = "phone", "Phone"
    EMAIL = "email", "Email"
    SIGNED_DOCUMENT = "signed_document", "Signed document"


class EstimateDecision(models.Model):
    """Immutable record of the customer's decision on a submitted estimate, entered by staff."""

    class Outcome(models.TextChoices):
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey("identity.Organization", on_delete=models.PROTECT, related_name="+")
    estimate = models.ForeignKey(Estimate, on_delete=models.PROTECT, related_name="decisions")
    outcome = models.CharField(max_length=10, choices=Outcome.choices)
    decided_by_name = models.CharField(max_length=150, help_text="Customer contact who decided.")
    method = models.CharField(max_length=20, choices=ApprovalMethod.choices)
    reason = models.TextField(blank=True)
    total_at_decision = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        help_text="Snapshot of the total the customer agreed to, kept as evidence.",
    )
    recorded_by = models.ForeignKey("identity.Membership", on_delete=models.PROTECT, related_name="+")
    recorded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["recorded_at"]
        constraints = [
            models.CheckConstraint(condition=Q(outcome__in=["approved", "rejected"]), name="decision_outcome_valid"),
        ]

    def __str__(self) -> str:
        return f"{self.outcome} by {self.decided_by_name}"
