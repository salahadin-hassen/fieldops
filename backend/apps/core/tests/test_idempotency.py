"""Idempotency-Key on payment recording (ADR-0009; acceptance criterion 7)."""

import threading

import pytest
from django.db import connection
from rest_framework.test import APIClient

from apps.billing.models import Payment
from conftest import Flow, Org


def test_key_is_required(flow, acme):
    inv = flow.issued_invoice()
    response = flow.mgr.post(
        acme.url(f"invoices/{inv['id']}/payments/"), {"amount": "10", "method": "cash", "received_on": "2026-01-01"}
    )
    assert response.status_code == 400 and response.json()["error"]["code"] == "idempotency_key_required"


def test_retry_with_same_key_replays_instead_of_paying_twice(flow, acme):
    inv = flow.issued_invoice()
    first = flow.pay(inv, "50.00", key="pay-attempt-0001")
    retry = flow.pay(inv, "50.00", key="pay-attempt-0001")
    assert first.status_code == retry.status_code == 201
    assert retry.json() == first.json()
    assert retry["Idempotent-Replayed"] == "true"
    assert Payment.objects.count() == 1


def test_same_key_with_different_body_is_refused(flow, acme):
    inv = flow.issued_invoice()
    flow.pay(inv, "50.00", key="pay-attempt-0002")
    response = flow.pay(inv, "60.00", key="pay-attempt-0002")
    assert response.status_code == 422 and response.json()["error"]["code"] == "idempotency_key_reused"
    assert Payment.objects.count() == 1


def test_failed_request_does_not_burn_the_key(flow, acme):
    inv = flow.issued_invoice()
    assert flow.pay(inv, "9999", key="pay-attempt-0003").status_code == 400
    assert not Payment.objects.exists()
    # Same key, same (corrected?) body: no stored response, so it runs again and fails the same way.
    assert flow.pay(inv, "9999", key="pay-attempt-0003").status_code == 400


def test_keys_are_scoped_per_user(flow, acme):
    inv = flow.issued_invoice()
    flow.pay(inv, "10.00", key="shared-key-0001")
    owner = acme.client(acme.owner)
    response = owner.post(
        acme.url(f"invoices/{inv['id']}/payments/"),
        {
            "amount": "10.00",
            "method": "check",
            "reference": "1042",
            "received_on": str(__import__("datetime").date.today()),
        },
        HTTP_IDEMPOTENCY_KEY="shared-key-0001",
    )
    assert response.status_code == 201 and "Idempotent-Replayed" not in response
    assert Payment.objects.count() == 2


@pytest.mark.concurrency
@pytest.mark.django_db(transaction=True)
def test_concurrent_duplicates_record_one_payment():
    """A double-click: two identical requests with one key, at the same instant."""
    org = Org("Idem Co")
    flow = Flow(org)
    inv = flow.issued_invoice()
    barrier = threading.Barrier(2)
    statuses: list[int] = []

    def submit():
        client = APIClient()
        client.force_authenticate(org.manager.user)
        try:
            barrier.wait(timeout=5)
            response = client.post(
                org.url(f"invoices/{inv['id']}/payments/"),
                {"amount": "20.00", "method": "cash", "received_on": "2026-01-01"},
                format="json",
                HTTP_IDEMPOTENCY_KEY="double-click-0001",
            )
            statuses.append(response.status_code)
        finally:
            connection.close()

    threads = [threading.Thread(target=submit) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=20)
    assert statuses == [201, 201]
    assert Payment.objects.filter(invoice_id=inv["id"]).count() == 1


def test_old_idempotency_records_are_purged(flow, acme):
    from datetime import timedelta

    from django.utils import timezone

    from apps.core.models import IdempotencyRecord
    from apps.core.tasks import purge_idempotency_records

    inv = flow.issued_invoice()
    flow.pay(inv, "10.00", key="old-key-00001")
    flow.pay(inv, "10.00", key="new-key-00001")
    IdempotencyRecord.objects.filter(key="old-key-00001").update(created_at=timezone.now() - timedelta(days=31))
    assert purge_idempotency_records() == 1
    assert list(IdempotencyRecord.objects.values_list("key", flat=True)) == ["new-key-00001"]
    assert Payment.objects.count() == 2  # only the replay record goes, never the payment
