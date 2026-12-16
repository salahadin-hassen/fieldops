from decimal import Decimal

import pytest
from django.db import IntegrityError, transaction

from apps.servicedesk.models import Estimate, EstimateStatus, RequestStatus, ServiceRequest


def new_estimate(flow, acme):
    sr = flow.request()
    est = flow.mgr.post(acme.url("estimates/"), {"service_request": sr["id"]}).json()
    return sr, est, acme.url(f"estimates/{est['id']}/")


def test_line_totals_round_half_up(flow, acme):
    _, est, url = new_estimate(flow, acme)
    flow.mgr.patch(url, {"tax_rate": "8.25"})
    est = flow.mgr.post(
        url + "lines/", {"kind": "material", "description": "Filter", "quantity": "1.5", "unit_price": "0.67"}
    ).json()
    assert est["lines"][0]["total"] == "1.01"  # 1.005 → 1.01, not banker's 1.00
    assert est["totals"]["tax"] == "0.08"  # 1.01 * 8.25% = 0.0833


def test_quantity_and_price_validation(flow, acme):
    _, _, url = new_estimate(flow, acme)
    bad = flow.mgr.post(url + "lines/", {"kind": "labor", "description": "x", "quantity": "0", "unit_price": "-1"})
    assert bad.status_code == 400
    assert set(bad.json()["error"]["fields"]) == {"quantity", "unit_price"}


def test_submit_requires_a_line(flow, acme):
    _, _, url = new_estimate(flow, acme)
    assert flow.mgr.post(url + "submit/").status_code == 400


def test_only_one_live_estimate_per_request(flow, acme):
    sr, est, _ = new_estimate(flow, acme)
    second = flow.mgr.post(acme.url("estimates/"), {"service_request": sr["id"]})
    assert second.status_code == 409
    assert second.json()["error"]["existing_id"] == est["id"]


def test_db_enforces_one_live_estimate(flow, acme):
    sr, est, _ = new_estimate(flow, acme)
    original = Estimate.objects.get(pk=est["id"])
    with pytest.raises(IntegrityError), transaction.atomic():
        Estimate.objects.create(
            organization=acme.organization, number=999, service_request_id=sr["id"], created_by=acme.manager
        )
    assert original.status == EstimateStatus.DRAFT


def test_revision_of_approved_estimate(flow, acme):
    est = flow.approved_estimate()
    url = acme.url(f"estimates/{est['id']}/")
    revision = flow.mgr.post(url + "revise/")
    assert revision.status_code == 201
    rev = revision.json()
    assert rev["version"] == 2 and rev["status"] == "draft" and rev["reference"] == f"EST-{est['number']} v2"
    assert [line["description"] for line in rev["lines"]] == ["Diagnose", "Capacitor"]
    assert rev["totals"] == est["totals"]
    old = flow.mgr.get(url).json()
    assert old["status"] == "superseded" and old["decisions"][0]["outcome"] == "approved"  # history kept
    assert ServiceRequest.objects.get(pk=est["service_request"]).status == RequestStatus.ESTIMATING
    # A superseded estimate can neither be converted nor revised again.
    assert flow.mgr.post(url + "convert/").status_code == 409
    assert flow.mgr.post(url + "revise/").status_code == 409


def test_converted_estimate_cannot_be_revised(flow, acme):
    wo = flow.work_order()
    est_id = wo["estimate"]["id"]
    response = flow.mgr.post(acme.url(f"estimates/{est_id}/revise/"))
    assert response.status_code == 409 and "WO-1001" in response.json()["error"]["message"]


def test_rejection_requires_reason_and_is_recorded(flow, acme):
    _, _, url = new_estimate(flow, acme)
    flow.mgr.post(url + "lines/", {"kind": "labor", "description": "x", "quantity": "1", "unit_price": "10"})
    flow.mgr.post(url + "submit/")
    assert flow.mgr.post(url + "reject/", {"decided_by_name": "Jane", "method": "email"}).status_code == 400
    est = flow.mgr.post(
        url + "reject/", {"decided_by_name": "Jane", "method": "email", "reason": "Too expensive"}
    ).json()
    assert est["status"] == "rejected" and est["decisions"][0]["reason"] == "Too expensive"
    assert flow.mgr.post(url + "convert/").status_code == 409


def test_withdraw_returns_to_draft(flow, acme):
    _, _, url = new_estimate(flow, acme)
    flow.mgr.post(url + "lines/", {"kind": "labor", "description": "x", "quantity": "1", "unit_price": "10"})
    flow.mgr.post(url + "submit/")
    assert (
        flow.mgr.post(
            url + "lines/", {"kind": "labor", "description": "y", "quantity": "1", "unit_price": "1"}
        ).status_code
        == 409
    )
    assert flow.mgr.post(url + "withdraw/").json()["status"] == "draft"
    assert (
        flow.mgr.post(
            url + "lines/", {"kind": "labor", "description": "y", "quantity": "1", "unit_price": "1"}
        ).status_code
        == 201
    )


def test_cancelled_request_blocks_estimate_actions(flow, acme):
    sr, _, url = new_estimate(flow, acme)
    assert flow.mgr.post(acme.url(f"service-requests/{sr['id']}/cancel/"), {"reason": "Duplicate"}).status_code == 200
    assert (
        flow.mgr.post(
            url + "lines/", {"kind": "labor", "description": "x", "quantity": "1", "unit_price": "1"}
        ).status_code
        == 409
    )
    assert flow.mgr.post(acme.url(f"service-requests/{sr['id']}/cancel/"), {"reason": "again"}).status_code == 409


def test_request_location_must_belong_to_customer(flow, acme):
    from conftest import create_customer

    _, other_location = create_customer(acme, "Someone Else")
    response = flow.mgr.post(
        acme.url("service-requests/"),
        {
            "customer": str(flow.customer.pk),
            "location": str(other_location.pk),
            "title": "x",
            "description": "y",
        },
    )
    assert response.status_code == 400 and "location" in response.json()["error"]["fields"]


def test_numbers_are_sequential_per_org(flow, acme, rival):
    from conftest import Flow

    assert flow.request()["reference"] == "SR-1001"
    assert flow.request()["reference"] == "SR-1002"
    assert Flow(rival).request()["reference"] == "SR-1001"


def test_decimal_helper():
    from apps.servicedesk.money import money

    assert money(Decimal("2.675")) == Decimal("2.68")


def test_request_edits_are_audited_and_locked_after_conversion(flow, acme):
    from apps.audit.models import AuditEvent

    sr = flow.request()
    url = acme.url(f"service-requests/{sr['id']}/")
    assert flow.mgr.patch(url, {"priority": "urgent", "status": "converted"}).json()["status"] == "open"
    assert AuditEvent.objects.get(action="service_request.updated").changes == {"fields": ["priority"]}
    wo = flow.work_order()
    converted_url = acme.url(f"service-requests/{wo['service_request']['id']}/")
    response = flow.mgr.patch(converted_url, {"title": "Changed after the fact"})
    assert response.status_code == 409 and response.json()["error"]["code"] == "invalid_transition"
