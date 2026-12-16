import uuid
from decimal import Decimal

from django.db import models
from django.db.models import Q

from apps.servicedesk.models import LineKind
from apps.servicedesk.money import money


class InvoiceStatus(models.TextChoices):
    DRAFT = "draft", "Draft"
    ISSUED = "issued", "Issued"
    PAID = "paid", "Paid"
    VOID = "void", "Void"


class Invoice(models.Model):
    """One live invoice per work order. Editable only as a draft; issued invoices are frozen and
    carry a bill-to snapshot so later customer edits never rewrite a sent document (ADR-0008)."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey("identity.Organization", on_delete=models.PROTECT, related_name="+")
    number = models.PositiveIntegerField()
    work_order = models.ForeignKey("workorders.WorkOrder", on_delete=models.PROTECT, related_name="invoices")
    status = models.CharField(max_length=10, choices=InvoiceStatus.choices, default=InvoiceStatus.DRAFT)
    tax_rate = models.DecimalField(max_digits=5, decimal_places=2, default=0)
    discount = models.DecimalField(max_digits=12, decimal_places=2, default=0, help_text="Amount off the subtotal.")
    notes = models.TextField(blank=True)
    due_date = models.DateField(null=True, blank=True)
    bill_to_name = models.CharField(max_length=150, blank=True, help_text="Snapshot taken at issue.")
    bill_to_address = models.CharField(max_length=400, blank=True, help_text="Snapshot taken at issue.")
    bill_to_email = models.EmailField(blank=True, help_text="Snapshot taken at issue.")
    issued_at = models.DateTimeField(null=True, blank=True)
    paid_at = models.DateTimeField(null=True, blank=True)
    void_reason = models.TextField(blank=True)
    created_by = models.ForeignKey("identity.Membership", on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(fields=["organization", "number"], name="uniq_invoice_number_per_org"),
            models.UniqueConstraint(
                fields=["work_order"], condition=~Q(status="void"), name="uniq_live_invoice_per_work_order"
            ),
            models.CheckConstraint(condition=Q(status__in=InvoiceStatus.values), name="invoice_status_valid"),
            models.CheckConstraint(condition=Q(tax_rate__gte=0) & Q(tax_rate__lte=100), name="invoice_tax_rate_range"),
            models.CheckConstraint(condition=Q(discount__gte=0), name="invoice_discount_non_negative"),
            models.CheckConstraint(
                condition=Q(status__in=["draft", "void"]) | Q(issued_at__isnull=False),
                name="invoice_issued_has_timestamp",
            ),
        ]
        indexes = [models.Index(fields=["organization", "status", "-created_at"])]

    def __str__(self) -> str:
        return self.reference

    @property
    def reference(self) -> str:
        return f"INV-{self.number}"

    def totals(self) -> dict[str, Decimal]:
        lines = list(self.lines.all())
        labor = sum((ln.total for ln in lines if ln.kind == LineKind.LABOR), Decimal("0"))
        materials = sum((ln.total for ln in lines if ln.kind == LineKind.MATERIAL), Decimal("0"))
        subtotal = money(labor + materials)
        discount = min(money(self.discount), subtotal)
        taxable = subtotal - discount
        tax = money(taxable * self.tax_rate / Decimal("100"))
        total = money(taxable + tax)
        paid = money(sum((p.amount for p in self.payments.all() if p.voided_at is None), Decimal("0")))
        return {
            "labor": money(labor),
            "materials": money(materials),
            "subtotal": subtotal,
            "discount": discount,
            "tax": tax,
            "total": total,
            "paid": paid,
            "balance": money(total - paid),
        }


class InvoiceLine(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey("identity.Organization", on_delete=models.PROTECT, related_name="+")
    invoice = models.ForeignKey(Invoice, on_delete=models.CASCADE, related_name="lines")
    position = models.PositiveSmallIntegerField(default=0)
    kind = models.CharField(max_length=10, choices=LineKind.choices)
    description = models.CharField(max_length=200)
    quantity = models.DecimalField(max_digits=10, decimal_places=2)
    unit_price = models.DecimalField(max_digits=12, decimal_places=2)

    class Meta:
        ordering = ["position", "id"]
        constraints = [
            models.CheckConstraint(condition=Q(quantity__gt=0), name="invoice_line_quantity_positive"),
            models.CheckConstraint(condition=Q(unit_price__gte=0), name="invoice_line_price_non_negative"),
            models.CheckConstraint(condition=Q(kind__in=LineKind.values), name="invoice_line_kind_valid"),
        ]

    def __str__(self) -> str:
        return f"{self.description} x{self.quantity}"

    @property
    def total(self) -> Decimal:
        return money(self.quantity * self.unit_price)


class PaymentMethod(models.TextChoices):
    CASH = "cash", "Cash"
    CHECK = "check", "Check"
    CARD = "card", "Card (terminal)"
    BANK_TRANSFER = "bank_transfer", "Bank transfer"
    OTHER = "other", "Other"


class Payment(models.Model):
    """A payment received outside FieldOps and recorded by staff. Never a simulated transaction.
    Never deleted: a mistaken entry is voided with a reason and stays in the history."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey("identity.Organization", on_delete=models.PROTECT, related_name="+")
    invoice = models.ForeignKey(Invoice, on_delete=models.PROTECT, related_name="payments")
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    method = models.CharField(max_length=16, choices=PaymentMethod.choices)
    reference = models.CharField(max_length=100, blank=True, help_text="Check number, transfer reference…")
    received_on = models.DateField()
    recorded_by = models.ForeignKey("identity.Membership", on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    voided_at = models.DateTimeField(null=True, blank=True)
    voided_by = models.ForeignKey(
        "identity.Membership", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    void_reason = models.TextField(blank=True)

    class Meta:
        ordering = ["received_on", "created_at"]
        constraints = [
            models.CheckConstraint(condition=Q(amount__gt=0), name="payment_amount_positive"),
            models.CheckConstraint(condition=Q(method__in=PaymentMethod.values), name="payment_method_valid"),
            models.CheckConstraint(
                condition=Q(voided_at__isnull=True) | (Q(voided_by__isnull=False) & ~Q(void_reason="")),
                name="payment_void_needs_actor_and_reason",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.amount} {self.method}"
