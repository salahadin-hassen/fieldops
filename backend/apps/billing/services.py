"""Invoices and manual payment records (ADR-0008).

Lock order: work order, then invoice, then payment.
"""

from datetime import timedelta
from decimal import Decimal

from django.db import transaction
from django.utils import timezone

from apps.audit.services import record
from apps.core.errors import AlreadyExists, BusinessRuleViolation, InvalidTransition
from apps.core.models import NumberSequence
from apps.notifications import services as notifications
from apps.workorders.models import WorkOrder, WorkOrderStatus

from .models import Invoice, InvoiceLine, InvoiceStatus, Payment


def _lock_invoice(membership, pk) -> Invoice:
    return Invoice.objects.select_for_update().get(pk=pk, organization=membership.organization)


def _require_draft(invoice: Invoice) -> None:
    if invoice.status != InvoiceStatus.DRAFT:
        raise InvalidTransition(
            f"{invoice.reference} is {invoice.get_status_display().lower()}; only drafts can be edited."
        )


@transaction.atomic
def create_invoice(membership, work_order: WorkOrder) -> Invoice:
    """Draft an invoice for completed work, pre-filled from the approved estimate."""
    work_order = WorkOrder.objects.select_for_update().get(pk=work_order.pk, organization=membership.organization)
    if work_order.status != WorkOrderStatus.COMPLETED:
        raise InvalidTransition(
            f"Invoice completed work only; {work_order.reference} is {work_order.get_status_display().lower()}."
        )
    live = work_order.invoices.exclude(status=InvoiceStatus.VOID).first()
    if live is not None:
        raise AlreadyExists(
            f"{work_order.reference} already has {live.reference}.", extra={"existing_id": str(live.pk)}
        )
    organization = membership.organization
    estimate = work_order.estimate
    invoice = Invoice.objects.create(
        organization=organization,
        number=NumberSequence.next(organization, "INV"),
        work_order=work_order,
        tax_rate=estimate.tax_rate if estimate else organization.default_tax_rate,
        due_date=timezone.localdate() + timedelta(days=organization.payment_terms_days),
        created_by=membership,
    )
    if estimate is not None:
        InvoiceLine.objects.bulk_create(
            InvoiceLine(
                organization=organization,
                invoice=invoice,
                position=line.position,
                kind=line.kind,
                description=line.description,
                quantity=line.quantity,
                unit_price=line.unit_price,
            )
            for line in estimate.lines.all()
        )
    record(membership, "invoice.created", invoice, changes={"work_order": work_order.reference})
    return invoice


@transaction.atomic
def update_invoice(membership, invoice: Invoice, **fields) -> Invoice:
    invoice = _lock_invoice(membership, invoice.pk)
    _require_draft(invoice)
    for key, value in fields.items():
        setattr(invoice, key, value)
    invoice.save()
    return invoice


@transaction.atomic
def add_line(membership, invoice: Invoice, **fields) -> InvoiceLine:
    invoice = _lock_invoice(membership, invoice.pk)
    _require_draft(invoice)
    fields.setdefault("position", invoice.lines.count())
    return InvoiceLine.objects.create(organization=membership.organization, invoice=invoice, **fields)


@transaction.atomic
def update_line(membership, line: InvoiceLine, **fields) -> InvoiceLine:
    _require_draft(_lock_invoice(membership, line.invoice_id))
    for key, value in fields.items():
        setattr(line, key, value)
    line.save()
    return line


@transaction.atomic
def delete_line(membership, line: InvoiceLine) -> None:
    _require_draft(_lock_invoice(membership, line.invoice_id))
    line.delete()


@transaction.atomic
def issue_invoice(membership, invoice: Invoice) -> Invoice:
    invoice = _lock_invoice(membership, invoice.pk)
    _require_draft(invoice)
    totals = invoice.totals()
    if not invoice.lines.exists():
        raise BusinessRuleViolation("Add at least one line before issuing.")
    if invoice.discount > totals["subtotal"]:
        raise BusinessRuleViolation(
            "The discount is larger than the subtotal.", extra={"fields": {"discount": ["Exceeds the subtotal."]}}
        )
    if totals["total"] <= 0:
        raise BusinessRuleViolation("An invoice must have a total above zero.")
    request = invoice.work_order.service_request
    customer, location = request.customer, request.location
    invoice.bill_to_name = customer.company_name or customer.name
    invoice.bill_to_address = location.one_line
    invoice.bill_to_email = customer.email
    invoice.status = InvoiceStatus.ISSUED
    invoice.issued_at = timezone.now()
    invoice.save()
    record(membership, "invoice.issued", invoice, changes={"total": totals["total"]})
    if invoice.bill_to_email:
        notifications.invoice_issued(invoice, totals["total"])
    return invoice


@transaction.atomic
def void_invoice(membership, invoice: Invoice, *, reason: str) -> Invoice:
    invoice = _lock_invoice(membership, invoice.pk)
    if invoice.status not in (InvoiceStatus.DRAFT, InvoiceStatus.ISSUED):
        raise InvalidTransition(f"Cannot void an invoice that is {invoice.get_status_display().lower()}.")
    if invoice.payments.filter(voided_at__isnull=True).exists():
        raise InvalidTransition("Void its payments first; an invoice with recorded payments cannot be voided.")
    if not reason.strip():
        raise BusinessRuleViolation("A reason is required.", extra={"fields": {"reason": ["Required."]}})
    invoice.status = InvoiceStatus.VOID
    invoice.void_reason = reason.strip()
    invoice.save()
    record(membership, "invoice.voided", invoice, changes={"reason": invoice.void_reason})
    return invoice


@transaction.atomic
def record_payment(
    membership, invoice: Invoice, *, amount: Decimal, method: str, received_on, reference: str = ""
) -> Payment:
    invoice = _lock_invoice(membership, invoice.pk)
    if invoice.status != InvoiceStatus.ISSUED:
        raise InvalidTransition(
            f"Payments can be recorded only against an issued invoice; {invoice.reference} is "
            f"{invoice.get_status_display().lower()}."
        )
    if received_on > timezone.localdate():
        raise BusinessRuleViolation(
            "The payment date cannot be in the future.", extra={"fields": {"received_on": ["In the future."]}}
        )
    balance = invoice.totals()["balance"]
    if amount > balance:
        raise BusinessRuleViolation(
            f"This is more than the balance due ({balance}).", extra={"fields": {"amount": [f"At most {balance}."]}}
        )
    payment = Payment.objects.create(
        organization=membership.organization,
        invoice=invoice,
        amount=amount,
        method=method,
        reference=reference.strip(),
        received_on=received_on,
        recorded_by=membership,
    )
    remaining = balance - amount
    if remaining == 0:
        invoice.status = InvoiceStatus.PAID
        invoice.paid_at = timezone.now()
        invoice.save(update_fields=["status", "paid_at"])
    record(
        membership,
        "invoice.payment_recorded",
        invoice,
        changes={"amount": amount, "method": method, "balance": remaining},
    )
    return payment


@transaction.atomic
def void_payment(membership, payment: Payment, *, reason: str) -> Payment:
    payment = Payment.objects.get(pk=payment.pk, organization=membership.organization)
    work_order = WorkOrder.objects.select_for_update().get(pk=payment.invoice.work_order_id)
    invoice = _lock_invoice(membership, payment.invoice_id)
    payment = Payment.objects.select_for_update().get(pk=payment.pk)
    if payment.voided_at is not None:
        raise InvalidTransition("This payment is already voided.")
    if work_order.status == WorkOrderStatus.CLOSED:
        raise InvalidTransition(f"{work_order.reference} is closed; its payments can no longer change.")
    if not reason.strip():
        raise BusinessRuleViolation("A reason is required.", extra={"fields": {"reason": ["Required."]}})
    payment.voided_at = timezone.now()
    payment.voided_by = membership
    payment.void_reason = reason.strip()
    payment.save()
    if invoice.status == InvoiceStatus.PAID:
        invoice.status = InvoiceStatus.ISSUED
        invoice.paid_at = None
        invoice.save(update_fields=["status", "paid_at"])
    record(
        membership,
        "invoice.payment_voided",
        invoice,
        changes={"amount": payment.amount, "reason": payment.void_reason},
    )
    return payment
