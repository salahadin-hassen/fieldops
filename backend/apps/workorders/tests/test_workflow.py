"""PRD acceptance criteria 1–9, driven through the public API exactly as the SPA does."""

from datetime import timedelta

from django.utils import timezone

from apps.audit.models import AuditEvent
from apps.servicedesk.models import RequestStatus, ServiceRequest
from apps.workorders.models import WorkOrder, WorkOrderTransition


def test_milestone_1_workflow_end_to_end(acme):
    mgr = acme.client(acme.manager)
    tech = acme.client(acme.tech)

    # Customer with a first location, in one call.
    response = mgr.post(
        acme.url("customers/"),
        {
            "name": "  Jane   Doe ",
            "email": "Jane@Example.COM",
            "phone": "(555) 010-2000",
            "initial_location": {"label": "Home", "address_line1": "12 Elm Street", "city": "Springfield"},
        },
        format="json",
    )
    assert response.status_code == 201, response.json()
    customer = response.json()
    assert (
        customer["name"] == "Jane Doe" and customer["email"] == "jane@example.com" and customer["phone"] == "5550102000"
    )
    location_id = customer["locations"][0]["id"]

    # Service request.
    sr = mgr.post(
        acme.url("service-requests/"),
        {
            "customer": customer["id"],
            "location": location_id,
            "title": "AC not cooling",
            "description": "Blows warm air since Monday.",
            "priority": "high",
        },
    ).json()
    assert sr["reference"] == "SR-1001" and sr["status"] == "open"

    # Estimate with lines; totals computed server-side.
    acme.organization.default_tax_rate = 10
    acme.organization.save()
    est = mgr.post(acme.url("estimates/"), {"service_request": sr["id"]}).json()
    assert est["tax_rate"] == "10.00"
    est_url = acme.url(f"estimates/{est['id']}/")
    mgr.post(
        est_url + "lines/",
        {"kind": "labor", "description": "Diagnose and repair", "quantity": "1.5", "unit_price": "90.00"},
    )
    est = mgr.post(
        est_url + "lines/", {"kind": "material", "description": "Run capacitor", "quantity": "2", "unit_price": "12.25"}
    ).json()
    assert est["totals"] == {
        "labor": "135.00",
        "materials": "24.50",
        "subtotal": "159.50",
        "tax": "15.95",
        "total": "175.45",
    }
    assert ServiceRequest.objects.get(pk=sr["id"]).status == RequestStatus.ESTIMATING

    # Submit and approve, with the approval evidence recorded.
    assert mgr.post(est_url + "submit/").json()["status"] == "submitted"
    est = mgr.post(est_url + "approve/", {"decided_by_name": "Jane Doe", "method": "phone"}).json()
    assert est["status"] == "approved"
    assert est["decisions"][0]["total_at_decision"] == "175.45"
    assert est["decisions"][0]["recorded_by"]["full_name"] == "Acme Cooling Manager"

    # Approved estimates are frozen.
    frozen = mgr.post(est_url + "lines/", {"kind": "labor", "description": "Extra", "quantity": "1", "unit_price": "1"})
    assert frozen.status_code == 409 and frozen.json()["error"]["code"] == "invalid_transition"

    # Convert, exactly once.
    response = mgr.post(est_url + "convert/")
    assert response.status_code == 201
    wo = response.json()
    assert wo["reference"] == "WO-1001" and wo["status"] == "draft" and wo["priority"] == "high"
    again = mgr.post(est_url + "convert/")
    assert again.status_code == 409 and again.json()["error"]["code"] == "already_exists"
    assert again.json()["error"]["existing_id"] == wo["id"]
    assert WorkOrder.objects.count() == 1
    assert ServiceRequest.objects.get(pk=sr["id"]).status == RequestStatus.CONVERTED

    # Schedule and assign.
    wo_url = acme.url(f"work-orders/{wo['id']}/")
    start = (timezone.now() + timedelta(hours=1)).replace(microsecond=0)
    wo = mgr.post(
        wo_url + "schedule/",
        {"scheduled_start": start.isoformat(), "scheduled_end": (start + timedelta(hours=2)).isoformat()},
    ).json()
    assert wo["status"] == "scheduled"
    wo = mgr.post(wo_url + "assign/", {"technician": str(acme.tech.pk)}).json()
    assert wo["status"] == "assigned" and wo["technician"]["full_name"] == "Acme Cooling Tech"

    # Technician sees it in their list and works it.
    mine = tech.get(acme.url("work-orders/?status=open")).json()
    assert [w["id"] for w in mine["results"]] == [wo["id"]]
    detail = tech.get(wo_url).json()
    assert detail["allowed_actions"] == ["start"]
    assert detail["estimate"] is None, "technicians do not see commercial data"
    assert detail["customer"]["phone"] == "5550102000" and "email" not in detail["customer"]
    assert detail["location"]["one_line"] == "12 Elm Street, Springfield"

    assert tech.post(wo_url + "start/").json()["status"] == "in_progress"
    assert (
        tech.post(
            wo_url + "labor/",
            {"work_date": str(timezone.localdate()), "hours": "1.75", "description": "Replaced capacitor"},
        ).status_code
        == 201
    )
    assert (
        tech.post(wo_url + "materials/", {"description": "Run capacitor 45/5 µF", "quantity": "1"}).status_code == 201
    )
    assert tech.post(wo_url + "notes/", {"body": "Customer asked about a service plan."}).status_code == 201
    wo = tech.post(
        wo_url + "submit/", {"completion_notes": "Replaced failed capacitor; cooling verified at 7°C split."}
    ).json()
    assert wo["status"] == "awaiting_review"

    # Manager reviews and completes.
    detail = mgr.get(wo_url).json()
    assert set(detail["allowed_actions"]) == {"request_rework", "approve"}
    wo = mgr.post(wo_url + "approve/").json()
    assert wo["status"] == "completed" and wo["completed_at"] is not None

    # Complete, ordered history.
    actions = list(WorkOrderTransition.objects.filter(work_order_id=wo["id"]).values_list("action", flat=True))
    assert actions == ["schedule", "assign", "start", "submit", "approve"]
    audit = set(AuditEvent.objects.filter(organization=acme.organization).values_list("action", flat=True))
    assert {
        "customer.created",
        "service_request.created",
        "estimate.approved",
        "work_order.created",
        "work_order.assign",
        "work_order.approve",
        "work_order.labor_recorded",
    } <= audit

    timeline = mgr.get(acme.url(f"service-requests/{sr['id']}/timeline/")).json()
    assert timeline[0]["action"] == "service_request.created" and timeline[-1]["action"] == "work_order.approve"
