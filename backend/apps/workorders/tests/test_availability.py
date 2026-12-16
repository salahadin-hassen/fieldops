from datetime import timedelta

from django.utils import timezone

from apps.workorders.models import TimeOff

T0 = (timezone.now() + timedelta(days=3)).replace(hour=9, minute=0, second=0, microsecond=0)


def add_leave(flow, acme, start=T0, hours=8, technician=None):
    return flow.mgr.post(
        acme.url("time-off/"),
        {
            "technician": str((technician or acme.tech).pk),
            "starts_at": start.isoformat(),
            "ends_at": (start + timedelta(hours=hours)).isoformat(),
            "reason": "Training",
        },
    )


def test_cannot_assign_during_time_off(flow, acme):
    assert add_leave(flow, acme).status_code == 201
    wo = flow.scheduled(start=T0 + timedelta(hours=2), hours=2)
    response = flow.mgr.post(acme.url(f"work-orders/{wo['id']}/assign/"), {"technician": str(acme.tech.pk)})
    assert response.status_code == 409
    error = response.json()["error"]
    assert error["code"] == "technician_unavailable" and error["time_off"]["reason"] == "Training"
    flow.assigned(start=T0 + timedelta(hours=2), hours=2, technician=acme.tech2)  # someone else is fine


def test_cannot_reschedule_an_assigned_job_into_time_off(flow, acme):
    wo = flow.assigned(start=T0 + timedelta(days=1), hours=2)
    add_leave(flow, acme)
    response = flow.mgr.post(
        acme.url(f"work-orders/{wo['id']}/schedule/"),
        {
            "scheduled_start": (T0 + timedelta(hours=1)).isoformat(),
            "scheduled_end": (T0 + timedelta(hours=2)).isoformat(),
        },
    )
    assert response.status_code == 409 and response.json()["error"]["code"] == "technician_unavailable"


def test_time_off_cannot_cover_booked_work_or_overlap(flow, acme):
    wo = flow.assigned(start=T0 + timedelta(hours=1), hours=2)
    response = add_leave(flow, acme)
    assert response.status_code == 409 and response.json()["error"]["conflicting_work_order"]["id"] == wo["id"]
    assert add_leave(flow, acme, start=T0 + timedelta(days=2)).status_code == 201
    overlap = add_leave(flow, acme, start=T0 + timedelta(days=2, hours=4))
    assert overlap.status_code == 409


def test_cancelled_time_off_frees_the_slot(flow, acme):
    leave = add_leave(flow, acme).json()
    assert flow.mgr.post(acme.url(f"time-off/{leave['id']}/cancel/")).status_code == 200
    assert TimeOff.objects.get(pk=leave["id"]).cancelled_at is not None
    flow.assigned(start=T0 + timedelta(hours=2), hours=2)


def test_time_off_only_for_active_technicians_and_managers_only(flow, acme):
    assert add_leave(flow, acme, technician=acme.manager).status_code == 400
    assert acme.client(acme.tech).post(acme.url("time-off/"), {}).status_code == 403


def test_schedule_board_payload(flow, acme):
    wo = flow.assigned(start=T0, hours=2)
    add_leave(flow, acme, start=T0, technician=acme.tech2)
    board = flow.mgr.get(acme.url(f"schedule/?date={T0.date()}&days=1")).json()
    assert {t["user"]["full_name"] for t in board["technicians"]} == {"Acme Cooling Tech", "Acme Cooling Tech Two"}
    assert [w["id"] for w in board["work_orders"]] == [wo["id"]]
    assert board["time_off"][0]["technician_name"] == "Acme Cooling Tech Two"
    assert flow.mgr.get(acme.url("schedule/?days=x")).status_code == 400
    assert acme.client(acme.tech).get(acme.url("schedule/")).status_code == 403
