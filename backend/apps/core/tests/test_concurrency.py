"""Races between two real database connections, for rules no single constraint can enforce."""

import threading
from datetime import timedelta

import pytest
from django.db import connection
from django.utils import timezone

from apps.billing.models import Payment
from apps.identity.models import Membership, Role
from apps.workorders.models import TimeOff, WorkOrder
from conftest import Flow, Org

pytestmark = [pytest.mark.concurrency, pytest.mark.django_db(transaction=True)]


def race(*calls):
    """Run the callables at the same instant, each on its own connection; return their results."""
    barrier = threading.Barrier(len(calls))
    results = [None] * len(calls)

    def run(i, call):
        try:
            barrier.wait(timeout=5)
            results[i] = call()
        finally:
            connection.close()

    threads = [threading.Thread(target=run, args=(i, c)) for i, c in enumerate(calls)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=30)
    return results


def test_reschedule_and_time_off_cannot_both_win():
    org = Org("Race Leave")
    flow = Flow(org)
    t0 = (timezone.now() + timedelta(days=2)).replace(hour=9, minute=0, second=0, microsecond=0)
    wo = flow.assigned(start=t0 + timedelta(days=1), hours=2)  # booked on another day
    mgr_a, mgr_b = org.client(org.manager), org.client(org.owner)
    statuses = race(
        lambda: (
            mgr_a.post(
                org.url(f"work-orders/{wo['id']}/schedule/"),
                {"scheduled_start": t0.isoformat(), "scheduled_end": (t0 + timedelta(hours=2)).isoformat()},
            ).status_code
        ),
        lambda: (
            mgr_b.post(
                org.url("time-off/"),
                {
                    "technician": str(org.tech.pk),
                    "starts_at": t0.isoformat(),
                    "ends_at": (t0 + timedelta(hours=8)).isoformat(),
                    "reason": "Course",
                },
            ).status_code
        ),
    )
    assert sorted(statuses) in ([200, 409], [201, 409])
    job = WorkOrder.objects.get(pk=wo["id"])
    overlapping_leave = TimeOff.objects.filter(
        technician=org.tech, starts_at__lt=job.scheduled_end, ends_at__gt=job.scheduled_start
    )
    assert not overlapping_leave.exists()


def test_two_payments_with_different_keys_cannot_overpay():
    org = Org("Race Pay")
    flow = Flow(org)
    inv = flow.issued_invoice()  # total 194.50
    clients = [org.client(org.manager), org.client(org.owner)]
    body = {"amount": "150.00", "method": "cash", "received_on": str(timezone.localdate())}
    statuses = race(
        *[
            (
                lambda c=c, i=i: (
                    c.post(
                        org.url(f"invoices/{inv['id']}/payments/"), body, HTTP_IDEMPOTENCY_KEY=f"race-key-{i}"
                    ).status_code
                )
            )
            for i, c in enumerate(clients)
        ]
    )
    assert sorted(statuses) == [201, 400]
    assert Payment.objects.filter(invoice_id=inv["id"]).count() == 1


def test_two_owners_cannot_demote_each_other_at_once():
    org = Org("Race Owners")
    second = org.manager
    second.role = Role.OWNER
    second.save(update_fields=["role"])
    a, b = org.client(org.owner), org.client(second)
    statuses = race(
        lambda: a.patch(org.url(f"members/{second.pk}/"), {"role": "manager"}).status_code,
        lambda: b.patch(org.url(f"members/{org.owner.pk}/"), {"role": "manager"}).status_code,
    )
    assert sorted(statuses) == [200, 400]
    assert Membership.objects.filter(organization=org.organization, role=Role.OWNER, is_active=True).count() == 1
