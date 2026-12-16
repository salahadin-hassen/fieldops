from datetime import timedelta

import pytest
from django.utils import timezone

from apps.workorders import state
from apps.workorders.models import WorkOrderStatus


def post(client, org, wo, action, data=None):
    return client.post(org.url(f"work-orders/{wo['id']}/{action.replace('_', '-')}/"), data or {})


def test_invalid_transition_is_rejected_with_409(flow, acme):
    wo = flow.work_order()  # draft
    response = post(flow.mgr, acme, wo, "approve")
    assert response.status_code == 409
    body = response.json()["error"]
    assert body["code"] == "invalid_transition" and body["current_status"] == "draft"
    assert "Cannot approve WO-1001: it is draft." == body["message"]


def test_repeated_transition_is_rejected_not_duplicated(flow, acme):
    wo = flow.assigned()
    tech = acme.client(acme.tech)
    assert post(tech, acme, wo, "start").status_code == 200
    again = post(tech, acme, wo, "start")
    assert again.status_code == 409
    from apps.workorders.models import WorkOrderTransition

    assert WorkOrderTransition.objects.filter(work_order_id=wo["id"], action="start").count() == 1


def test_status_field_is_not_writable(flow, acme):
    wo = flow.work_order()
    response = flow.mgr.patch(acme.url(f"work-orders/{wo['id']}/"), {"status": "completed"})
    assert response.status_code == 405
    assert flow.mgr.get(acme.url(f"work-orders/{wo['id']}/")).json()["status"] == "draft"


def test_only_assignee_can_start(flow, acme):
    wo = flow.assigned(technician=acme.tech)
    # The other technician cannot even see the job.
    assert post(acme.client(acme.tech2), acme, wo, "start").status_code == 404
    # A manager can see it but is not allowed to start work on the technician's behalf.
    response = post(flow.mgr, acme, wo, "start")
    assert response.status_code == 403 and response.json()["error"]["code"] == "permission_denied"


def test_technician_cannot_approve_own_work(flow, acme):
    wo = flow.in_progress()
    tech = acme.client(acme.tech)
    tech.post(
        acme.url(f"work-orders/{wo['id']}/labor/"),
        {"work_date": str(timezone.localdate()), "hours": "1", "description": "x"},
    )
    assert post(tech, acme, wo, "submit", {"completion_notes": "Done"}).status_code == 200
    assert post(tech, acme, wo, "approve").status_code == 403


def test_submit_requires_notes_and_labor(flow, acme):
    wo = flow.in_progress()
    tech = acme.client(acme.tech)
    no_notes = post(tech, acme, wo, "submit", {"completion_notes": "  "})
    assert no_notes.status_code == 400 and "completion_notes" in no_notes.json()["error"]["fields"]
    no_labor = post(tech, acme, wo, "submit", {"completion_notes": "Fixed"})
    assert no_labor.status_code == 400 and "labor" in no_labor.json()["error"]["message"].lower()


def test_pause_requires_reason_and_resume(flow, acme):
    wo = flow.in_progress()
    tech = acme.client(acme.tech)
    assert post(tech, acme, wo, "pause").status_code == 400
    assert post(tech, acme, wo, "pause", {"reason": "Waiting for part"}).json()["status"] == "on_hold"
    assert post(tech, acme, wo, "resume").json()["status"] == "in_progress"


def test_rework_cycle(flow, acme):
    wo = flow.in_progress()
    tech = acme.client(acme.tech)
    tech.post(
        acme.url(f"work-orders/{wo['id']}/labor/"),
        {"work_date": str(timezone.localdate()), "hours": "1", "description": "x"},
    )
    post(tech, acme, wo, "submit", {"completion_notes": "Done"})
    assert post(flow.mgr, acme, wo, "request_rework").status_code == 400  # reason required
    assert post(flow.mgr, acme, wo, "request_rework", {"reason": "Photos missing"}).json()["status"] == "in_progress"


def test_cancel_rules(flow, acme):
    wo = flow.in_progress()
    response = post(flow.mgr, acme, wo, "cancel", {"reason": "Customer changed mind"})
    assert response.status_code == 409  # in-progress work must be paused first
    post(flow.mgr, acme, wo, "pause", {"reason": "Customer on hold"})
    assert post(flow.mgr, acme, wo, "cancel", {"reason": "Customer changed mind"}).json()["status"] == "cancelled"
    # Cancelled work orders are read-only.
    note = flow.mgr.post(acme.url(f"work-orders/{wo['id']}/notes/"), {"body": "late note"})
    assert note.status_code == 409


def test_labor_only_by_assignee_while_in_progress(flow, acme):
    wo = flow.assigned()
    tech = acme.client(acme.tech)
    entry = {"work_date": str(timezone.localdate()), "hours": "1", "description": "x"}
    assert tech.post(acme.url(f"work-orders/{wo['id']}/labor/"), entry).status_code == 409  # not started
    post(tech, acme, wo, "start")
    assert flow.mgr.post(acme.url(f"work-orders/{wo['id']}/labor/"), entry).status_code == 403
    assert tech.post(acme.url(f"work-orders/{wo['id']}/labor/"), {**entry, "hours": "25"}).status_code == 400
    future = str(timezone.localdate() + timedelta(days=3))
    assert tech.post(acme.url(f"work-orders/{wo['id']}/labor/"), {**entry, "work_date": future}).status_code == 400
    assert tech.post(acme.url(f"work-orders/{wo['id']}/labor/"), entry).status_code == 201


def test_reassignment_moves_visibility(flow, acme):
    wo = flow.assigned(technician=acme.tech)
    flow.mgr.post(acme.url(f"work-orders/{wo['id']}/assign/"), {"technician": str(acme.tech2.pk)})
    assert acme.client(acme.tech).get(acme.url(f"work-orders/{wo['id']}/")).status_code == 404
    assert acme.client(acme.tech2).get(acme.url(f"work-orders/{wo['id']}/")).status_code == 200


def test_cannot_assign_a_manager_or_inactive_technician(flow, acme):
    wo = flow.scheduled()
    url = acme.url(f"work-orders/{wo['id']}/assign/")
    assert flow.mgr.post(url, {"technician": str(acme.manager.pk)}).status_code == 400
    acme.tech2.is_active = False
    acme.tech2.save()
    assert flow.mgr.post(url, {"technician": str(acme.tech2.pk)}).status_code == 400


@pytest.mark.parametrize("status_value", list(WorkOrderStatus.values))
def test_allowed_actions_are_consistent_with_the_table(status_value, acme):
    """allowed_actions never offers an action whose from-states exclude the current status."""

    class Fake:
        status = status_value
        assigned_technician_id = acme.tech.pk

    for membership in (acme.owner, acme.manager, acme.tech, acme.tech2):
        for name in state.allowed_actions(Fake, membership):
            assert status_value in state.TRANSITIONS[name].from_states
        if membership is acme.tech2:
            assert all(not state.TRANSITIONS[n].assignee_only for n in state.allowed_actions(Fake, membership))
