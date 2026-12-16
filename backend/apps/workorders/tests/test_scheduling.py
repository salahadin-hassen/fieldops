"""Double-booking prevention (ADR-0005, security.md T7)."""

import threading
from datetime import timedelta

import pytest
from django.db import IntegrityError, connection, transaction
from django.utils import timezone

from apps.core.errors import ScheduleConflict
from apps.workorders import services
from apps.workorders.models import WorkOrder, WorkOrderStatus
from conftest import Flow, Org

T0 = (timezone.now() + timedelta(days=2)).replace(hour=9, minute=0, second=0, microsecond=0)


def test_overlapping_assignment_is_rejected_with_details(flow, acme):
    first = flow.assigned(start=T0, hours=2)
    second = flow.scheduled(start=T0 + timedelta(hours=1), hours=2)
    response = flow.mgr.post(acme.url(f"work-orders/{second['id']}/assign/"), {"technician": str(acme.tech.pk)})
    assert response.status_code == 409
    error = response.json()["error"]
    assert error["code"] == "schedule_conflict"
    assert error["conflicting_work_order"] == {"id": first["id"], "reference": first["reference"]}


def test_back_to_back_jobs_are_allowed(flow, acme):
    flow.assigned(start=T0, hours=2)
    flow.assigned(start=T0 + timedelta(hours=2), hours=1)  # starts exactly when the first ends


def test_other_technician_can_take_the_overlapping_slot(flow, acme):
    flow.assigned(start=T0, hours=2, technician=acme.tech)
    flow.assigned(start=T0, hours=2, technician=acme.tech2)


def test_rescheduling_an_assigned_job_into_a_conflict_is_rejected(flow, acme):
    flow.assigned(start=T0, hours=2)
    later = flow.assigned(start=T0 + timedelta(hours=4), hours=2)
    response = flow.mgr.post(
        acme.url(f"work-orders/{later['id']}/schedule/"),
        {
            "scheduled_start": (T0 + timedelta(hours=1)).isoformat(),
            "scheduled_end": (T0 + timedelta(hours=3)).isoformat(),
        },
    )
    assert response.status_code == 409 and response.json()["error"]["code"] == "schedule_conflict"


def test_cancelled_and_completed_jobs_free_the_slot(flow, acme):
    first = flow.assigned(start=T0, hours=2)
    flow.mgr.post(acme.url(f"work-orders/{first['id']}/cancel/"), {"reason": "Customer cancelled"})
    flow.assigned(start=T0, hours=2)


def test_schedule_validation(flow, acme):
    wo = flow.work_order()
    url = acme.url(f"work-orders/{wo['id']}/schedule/")
    backwards = flow.mgr.post(
        url, {"scheduled_start": T0.isoformat(), "scheduled_end": (T0 - timedelta(hours=1)).isoformat()}
    )
    assert backwards.status_code == 400 and "scheduled_end" in backwards.json()["error"]["fields"]
    too_long = flow.mgr.post(
        url, {"scheduled_start": T0.isoformat(), "scheduled_end": (T0 + timedelta(days=15)).isoformat()}
    )
    assert too_long.status_code == 400


def test_assign_requires_a_schedule(flow, acme):
    wo = flow.work_order()
    response = flow.mgr.post(acme.url(f"work-orders/{wo['id']}/assign/"), {"technician": str(acme.tech.pk)})
    assert response.status_code == 409 and response.json()["error"]["code"] == "invalid_transition"


def test_database_constraint_blocks_double_booking_even_without_the_service(flow, acme):
    first = flow.assigned(start=T0, hours=2)
    second = WorkOrder.objects.get(pk=flow.scheduled(start=T0 + timedelta(minutes=30), hours=1)["id"])
    second.assigned_technician = acme.tech
    second.status = WorkOrderStatus.ASSIGNED
    with pytest.raises(IntegrityError, match="work_order_no_technician_double_booking"), transaction.atomic():
        second.save()
    assert WorkOrder.objects.get(pk=first["id"]).status == WorkOrderStatus.ASSIGNED


def test_database_requires_technician_for_assigned_states(flow):
    wo = WorkOrder.objects.get(pk=flow.work_order()["id"])
    wo.status = WorkOrderStatus.IN_PROGRESS
    with pytest.raises(IntegrityError, match="work_order_assigned_states_need_technician"), transaction.atomic():
        wo.save()


@pytest.mark.concurrency
@pytest.mark.django_db(transaction=True)
def test_concurrent_assignments_cannot_double_book():
    """Two dispatchers assign the same technician to overlapping jobs at the same instant."""
    org = Org("Race Co")
    flow = Flow(org)
    a = WorkOrder.objects.get(pk=flow.scheduled(start=T0, hours=2)["id"])
    b = WorkOrder.objects.get(pk=flow.scheduled(start=T0 + timedelta(hours=1), hours=2)["id"])

    barrier = threading.Barrier(2)
    outcomes: list[str] = []

    def dispatch(work_order):
        try:
            barrier.wait(timeout=5)
            services.assign(org.manager, work_order, technician=org.tech)
            outcomes.append("ok")
        except ScheduleConflict:
            outcomes.append("conflict")
        finally:
            connection.close()

    threads = [threading.Thread(target=dispatch, args=(wo,)) for wo in (a, b)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=20)

    assert sorted(outcomes) == ["conflict", "ok"]
    assert WorkOrder.objects.filter(assigned_technician=org.tech, status=WorkOrderStatus.ASSIGNED).count() == 1


@pytest.mark.concurrency
@pytest.mark.django_db(transaction=True)
def test_concurrent_conversions_create_one_work_order():
    from apps.core.errors import AlreadyExists
    from apps.servicedesk import services as desk
    from apps.servicedesk.models import Estimate

    org = Org("Convert Co")
    estimate = Estimate.objects.get(pk=Flow(org).approved_estimate()["id"])
    barrier = threading.Barrier(3)
    outcomes: list[str] = []

    def convert():
        try:
            barrier.wait(timeout=5)
            desk.convert_to_work_order(org.manager, estimate)
            outcomes.append("ok")
        except AlreadyExists:
            outcomes.append("exists")
        finally:
            connection.close()

    threads = [threading.Thread(target=convert) for _ in range(3)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=20)
    assert sorted(outcomes) == ["exists", "exists", "ok"]
    assert WorkOrder.objects.filter(estimate=estimate).count() == 1
