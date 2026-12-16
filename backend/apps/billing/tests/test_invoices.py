"""Invoices and payments (PRD Milestone 2; acceptance criterion 8: unauthorized invoice changes)."""

import pytest
from django.utils import timezone

from apps.billing.models import Invoice, Payment


def test_invoice_is_drafted_from_the_approved_estimate(flow, acme):
    wo = flow.completed()
    response = flow.mgr.post(acme.url("invoices/"), {"work_order": wo["id"]})
    assert response.status_code == 201
    inv = response.json()
    assert inv["reference"] == "INV-1001" and inv["status"] == "draft"
    assert [ln["description"] for ln in inv["lines"]] == ["Diagnose", "Capacitor"]
    assert inv["totals"]["total"] == "194.50"  # 2 x 85 + 24.50, no tax
    assert inv["due_date"] == str(timezone.localdate() + timezone.timedelta(days=14))


def test_only_completed_work_can_be_invoiced_and_only_once(flow, acme):
    early = flow.in_progress()
    response = flow.mgr.post(acme.url("invoices/"), {"work_order": early["id"]})
    assert response.status_code == 409 and response.json()["error"]["code"] == "invalid_transition"
    wo = flow.completed(technician=acme.tech2)
    first = flow.mgr.post(acme.url("invoices/"), {"work_order": wo["id"]}).json()
    again = flow.mgr.post(acme.url("invoices/"), {"work_order": wo["id"]})
    assert again.status_code == 409 and again.json()["error"]["existing_id"] == first["id"]


def test_discount_and_tax_math(flow, acme):
    wo = flow.completed()
    inv = flow.mgr.post(acme.url("invoices/"), {"work_order": wo["id"]}).json()
    url = acme.url(f"invoices/{inv['id']}/")
    totals = flow.mgr.patch(url, {"discount": "14.50", "tax_rate": "10"}).json()["totals"]
    assert totals == {
        "labor": "170.00",
        "materials": "24.50",
        "subtotal": "194.50",
        "discount": "14.50",
        "tax": "18.00",
        "total": "198.00",
        "paid": "0.00",
        "balance": "198.00",
    }
    assert flow.mgr.patch(url, {"discount": "500"}).status_code == 200  # allowed on a draft…
    issue = flow.mgr.post(url + "issue/")
    assert issue.status_code == 400 and "discount" in issue.json()["error"]["fields"]  # …but not issued


def test_issued_invoice_is_frozen_and_snapshots_bill_to(flow, acme):
    inv = flow.issued_invoice()
    url = acme.url(f"invoices/{inv['id']}/")
    assert inv["bill_to_name"] == "Jane Doe" and inv["bill_to_address"] == "1 Main St, Springfield"
    line_id = inv["lines"][0]["id"]
    for response in (
        flow.mgr.patch(url, {"discount": "5"}),
        flow.mgr.post(url + "lines/", {"kind": "labor", "description": "x", "quantity": "1", "unit_price": "1"}),
        flow.mgr.patch(url + f"lines/{line_id}/", {"unit_price": "0"}),
        flow.mgr.delete(url + f"lines/{line_id}/"),
        flow.mgr.post(url + "issue/"),
    ):
        assert response.status_code == 409, response.json()
    # Later customer edits don't rewrite the sent invoice.
    flow.customer.name = "Jane Smith"
    flow.customer.save()
    assert flow.mgr.get(url).json()["bill_to_name"] == "Jane Doe"


def test_partial_payments_then_paid(flow, acme):
    inv = flow.issued_invoice()
    first = flow.pay(inv, "100.00")
    assert first.status_code == 201
    assert first.json()["status"] == "issued" and first.json()["totals"]["balance"] == "94.50"
    second = flow.pay(inv, "94.50").json()
    assert second["status"] == "paid" and second["paid_at"] and second["totals"]["balance"] == "0.00"
    late = flow.pay(inv, "1.00")
    assert late.status_code == 409  # paid invoices take no more payments


def test_overpayment_and_bad_payments_are_rejected(flow, acme):
    inv = flow.issued_invoice()
    over = flow.pay(inv, "194.51")
    assert over.status_code == 400 and "amount" in over.json()["error"]["fields"]
    zero = flow.pay(inv, "0")
    assert zero.status_code == 400
    future = flow.mgr.post(
        acme.url(f"invoices/{inv['id']}/payments/"),
        {"amount": "10", "method": "cash", "received_on": str(timezone.localdate() + timezone.timedelta(days=2))},
        HTTP_IDEMPOTENCY_KEY="future-date-key-1",
    )
    assert future.status_code == 400
    assert Payment.objects.count() == 0


def test_payments_need_an_issued_invoice(flow, acme):
    wo = flow.completed()
    draft = flow.mgr.post(acme.url("invoices/"), {"work_order": wo["id"]}).json()
    assert flow.pay(draft, "10").status_code == 409


def test_voiding_a_payment_keeps_history_and_reopens_the_balance(flow, acme):
    inv = flow.issued_invoice()
    paid = flow.pay(inv, "194.50").json()
    payment_id = paid["payments"][0]["id"]
    url = acme.url(f"invoices/{inv['id']}/payments/{payment_id}/void/")
    assert flow.mgr.post(url, {"reason": ""}).status_code == 400
    voided = flow.mgr.post(url, {"reason": "Check bounced"}).json()
    assert voided["status"] == "issued" and voided["totals"]["balance"] == "194.50"
    assert voided["payments"][0]["void_reason"] == "Check bounced"
    assert Payment.objects.filter(pk=payment_id).exists()  # never deleted
    assert flow.mgr.post(url, {"reason": "again"}).status_code == 409


def test_closing_requires_a_paid_invoice(flow, acme):
    wo = flow.completed()
    close = acme.url(f"work-orders/{wo['id']}/close/")
    no_invoice = flow.mgr.post(close)
    assert no_invoice.status_code == 409 and "no invoice" in no_invoice.json()["error"]["message"]
    inv = flow.mgr.post(acme.url("invoices/"), {"work_order": wo["id"]}).json()
    flow.mgr.post(acme.url(f"invoices/{inv['id']}/issue/"))
    unpaid = flow.mgr.post(close)
    assert unpaid.status_code == 409 and "issued" in unpaid.json()["error"]["message"]
    flow.pay(inv, "194.50")
    assert flow.mgr.post(close).json()["status"] == "closed"
    # Money on a closed job is final.
    payment_id = Invoice.objects.get(pk=inv["id"]).payments.get().pk
    void = flow.mgr.post(acme.url(f"invoices/{inv['id']}/payments/{payment_id}/void/"), {"reason": "oops"})
    assert void.status_code == 409


def test_void_invoice_rules(flow, acme):
    inv = flow.issued_invoice()
    url = acme.url(f"invoices/{inv['id']}/void/")
    flow.pay(inv, "10")
    assert flow.mgr.post(url, {"reason": "Wrong customer"}).status_code == 409  # has payments
    payment_id = Invoice.objects.get(pk=inv["id"]).payments.get().pk
    flow.mgr.post(acme.url(f"invoices/{inv['id']}/payments/{payment_id}/void/"), {"reason": "entered twice"})
    assert flow.mgr.post(url, {"reason": "Wrong customer"}).json()["status"] == "void"
    # A voided invoice frees the work order for a corrected one.
    replacement = flow.mgr.post(acme.url("invoices/"), {"work_order": inv["work_order"]["id"]})
    assert replacement.status_code == 201 and replacement.json()["reference"] == "INV-1002"


@pytest.mark.parametrize(
    "method,path,body",
    [
        ("get", "invoices/", None),
        ("post", "invoices/", {}),
        ("get", "invoices/{id}/", None),
        ("patch", "invoices/{id}/", {"discount": "100"}),
        ("post", "invoices/{id}/payments/", {"amount": "1", "method": "cash", "received_on": "2026-01-01"}),
        ("post", "invoices/{id}/void/", {"reason": "x"}),
    ],
)
def test_technicians_cannot_read_or_change_invoices(flow, acme, method, path, body):
    inv = flow.issued_invoice()
    tech = acme.client(acme.tech)
    response = getattr(tech, method)(acme.url(path.format(id=inv["id"])), body, HTTP_IDEMPOTENCY_KEY="tech-attempt-1")
    assert response.status_code == 403
    assert Invoice.objects.get(pk=inv["id"]).discount == 0 and not Payment.objects.exists()


def test_billing_is_audited(flow, acme):
    from apps.audit.models import AuditEvent

    inv = flow.issued_invoice()
    flow.pay(inv, "50")
    actions = list(
        AuditEvent.objects.filter(target_id=inv["id"]).values_list("action", flat=True).order_by("created_at")
    )
    assert actions == ["invoice.created", "invoice.issued", "invoice.payment_recorded"]


def test_work_order_shows_its_invoice_to_managers_only(flow, acme):
    inv = flow.issued_invoice()
    url = acme.url(f"work-orders/{inv['work_order']['id']}/")
    assert flow.mgr.get(url).json()["invoice"] == {"id": inv["id"], "reference": "INV-1001", "status": "issued"}
    assert acme.client(acme.tech).get(url).json()["invoice"] is None


def test_request_timeline_includes_billing(flow, acme):
    inv = flow.issued_invoice()
    flow.pay(inv, "194.50")
    sr_id = flow.mgr.get(acme.url(f"work-orders/{inv['work_order']['id']}/")).json()["service_request"]["id"]
    events = flow.mgr.get(acme.url(f"service-requests/{sr_id}/timeline/")).json()
    actions = [e["action"] for e in events]
    assert actions[-3:] == ["invoice.created", "invoice.issued", "invoice.payment_recorded"]
