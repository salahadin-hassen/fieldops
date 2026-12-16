"""No N+1 queries: each list endpoint must use the same number of queries for 1 row as for 4."""

from datetime import timedelta

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

LISTS = [
    "customers/",
    "service-requests/",
    "estimates/",
    "work-orders/",
    "invoices/",
    "audit-events/",
    "members/",
    "notifications/",
    "time-off/",
    "overview/",
    "schedule/?days=7",
]


def _job(flow, acme, i):
    start = (timezone.now() + timedelta(days=1 + i)).replace(hour=9, minute=0, second=0, microsecond=0)
    inv = flow.issued_invoice(start=start)
    flow.pay(inv, "10.00")
    flow.mgr.post(
        acme.url("time-off/"),
        {
            "technician": str(acme.tech2.pk),
            "starts_at": (start + timedelta(hours=1)).isoformat(),
            "ends_at": (start + timedelta(hours=2)).isoformat(),
            "reason": f"Appointment {i}",
        },
    )


def _count(client, url) -> int:
    with CaptureQueriesContext(connection) as ctx:
        response = client.get(url)
    assert response.status_code == 200, response.json()
    return len(ctx)


@pytest.fixture
def scaled(flow, acme):
    _job(flow, acme, 0)
    small = {path: _count(flow.mgr, acme.url(path)) for path in LISTS}
    for i in range(1, 4):
        _job(flow, acme, i)
    return small


@pytest.mark.parametrize("path", LISTS)
def test_list_queries_do_not_grow_with_rows(scaled, flow, acme, path):
    assert _count(flow.mgr, acme.url(path)) == scaled[path]


def test_detail_pages_have_bounded_queries(flow, acme):
    _job(flow, acme, 0)
    inv = flow.mgr.get(acme.url("invoices/")).json()["results"][0]
    wo_id = inv["work_order"]["id"]
    for url, limit in [(f"invoices/{inv['id']}/", 12), (f"work-orders/{wo_id}/", 16)]:
        assert _count(flow.mgr, acme.url(url)) <= limit, url


def test_technician_job_list_is_bounded(flow, acme):
    for i in range(3):
        start = (timezone.now() + timedelta(days=1 + i)).replace(hour=9, minute=0, second=0, microsecond=0)
        flow.assigned(start=start)
    tech = acme.client(acme.tech)
    first = _count(tech, acme.url("work-orders/?page_size=1"))
    assert _count(tech, acme.url("work-orders/")) == first
