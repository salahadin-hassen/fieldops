"""Outbox notifications (ADR-0006; acceptance criterion 9: failed notifications retry safely)."""

from datetime import timedelta
from unittest import mock

import pytest
from django.core import mail
from django.utils import timezone

from apps.notifications import services
from apps.notifications.models import Notification, NotificationKind, NotificationStatus
from apps.workorders.models import AssignmentRecord, WorkOrderTransition


def test_assignment_queues_one_notification_for_the_technician(flow, acme):
    wo = flow.assigned()
    [n] = Notification.objects.filter(kind=NotificationKind.WORK_ORDER_ASSIGNED)
    assert n.recipient_email == acme.tech.user.email and n.status == NotificationStatus.PENDING
    assert wo["reference"] in n.subject and str(n.target_id) == wo["id"]


def test_delivery_happens_after_commit(flow, acme, django_capture_on_commit_callbacks):
    with django_capture_on_commit_callbacks(execute=True):
        flow.assigned()
    n = Notification.objects.get(kind=NotificationKind.WORK_ORDER_ASSIGNED)
    assert n.status == NotificationStatus.SENT and n.attempts == 1 and n.sent_at
    assert [m.to for m in mail.outbox] == [[acme.tech.user.email]]


def test_rolled_back_business_change_sends_nothing(flow, acme, django_capture_on_commit_callbacks):
    wo = flow.scheduled()
    with django_capture_on_commit_callbacks(execute=True) as callbacks:
        with mock.patch("apps.workorders.services._save_transition", side_effect=RuntimeError("boom")):
            with pytest.raises(RuntimeError):
                flow.mgr.post(acme.url(f"work-orders/{wo['id']}/assign/"), {"technician": str(acme.tech.pk)})
    assert callbacks == [] and not Notification.objects.exists() and mail.outbox == []


def test_same_business_event_is_never_queued_twice(flow, acme):
    flow.assigned()
    wo = Notification.objects.get().target_id
    from apps.workorders.models import WorkOrder

    work_order = WorkOrder.objects.get(pk=wo)
    assignment = AssignmentRecord.objects.get(work_order=work_order)
    from django.db import transaction

    with transaction.atomic():
        assert services.work_order_assigned(work_order, acme.tech, assignment.pk) is None
    assert Notification.objects.count() == 1


def test_submit_notifies_managers_and_rework_notifies_technician(flow, acme):
    wo = flow.in_progress()
    tech = acme.client(acme.tech)
    tech.post(
        acme.url(f"work-orders/{wo['id']}/labor/"),
        {"work_date": str(timezone.localdate()), "hours": "1", "description": "x"},
    )
    tech.post(acme.url(f"work-orders/{wo['id']}/submit/"), {"completion_notes": "done"})
    review = Notification.objects.filter(kind=NotificationKind.WORK_ORDER_READY_FOR_REVIEW)
    assert sorted(review.values_list("recipient_email", flat=True)) == sorted(
        [acme.owner_user.email, acme.manager.user.email]
    )
    flow.mgr.post(acme.url(f"work-orders/{wo['id']}/request-rework/"), {"reason": "Photos missing"})
    rework = Notification.objects.get(kind=NotificationKind.WORK_ORDER_REWORK)
    assert rework.recipient_email == acme.tech.user.email and "Photos missing" in rework.body


def test_reassignment_tells_both_technicians(flow, acme):
    wo = flow.assigned(technician=acme.tech)
    flow.mgr.post(acme.url(f"work-orders/{wo['id']}/assign/"), {"technician": str(acme.tech2.pk)})
    kinds = set(Notification.objects.values_list("kind", "recipient_email"))
    assert (NotificationKind.WORK_ORDER_ASSIGNED, acme.tech2.user.email) in kinds
    assert (NotificationKind.WORK_ORDER_UNASSIGNED, acme.tech.user.email) in kinds


def test_failures_back_off_then_dead_letter(flow):
    flow.assigned()
    n = Notification.objects.get()
    with mock.patch("apps.notifications.services.send_mail", side_effect=ConnectionError("smtp down")):
        assert services.deliver(n.pk) == "retry"
        n.refresh_from_db()
        assert n.status == NotificationStatus.PENDING and n.attempts == 1 and "smtp down" in n.last_error
        assert n.next_attempt_at > timezone.now() + timedelta(seconds=25)
        assert services.due_ids() == []  # not due yet
        for _ in range(services.MAX_ATTEMPTS - 1):
            Notification.objects.filter(pk=n.pk).update(next_attempt_at=timezone.now())
            services.deliver(n.pk)
    n.refresh_from_db()
    assert n.status == NotificationStatus.FAILED and n.attempts == services.MAX_ATTEMPTS
    assert services.deliver(n.pk) == "skipped"  # dead letters are not retried automatically


def test_manual_retry_resends_only_the_message(flow, acme):
    flow.assigned()
    n = Notification.objects.get()
    Notification.objects.filter(pk=n.pk).update(status=NotificationStatus.FAILED, attempts=5, last_error="x")
    transitions_before = WorkOrderTransition.objects.count()
    assignments_before = AssignmentRecord.objects.count()

    response = flow.mgr.post(acme.url(f"notifications/{n.pk}/retry/"))
    assert response.status_code == 200 and response.json()["status"] == "pending"
    assert services.deliver(n.pk) == "sent"
    assert services.deliver(n.pk) == "skipped"  # a second worker run sends nothing
    assert len(mail.outbox) == 1
    # Retrying delivery never repeats the business operation.
    assert WorkOrderTransition.objects.count() == transitions_before
    assert AssignmentRecord.objects.count() == assignments_before
    assert flow.mgr.post(acme.url(f"notifications/{n.pk}/retry/")).status_code == 409


def test_sweeper_picks_up_rows_the_broker_never_received(flow):
    with mock.patch("apps.notifications.tasks.deliver_notification.delay", side_effect=ConnectionError("redis down")):
        flow.assigned()  # on_commit dispatch would fail; the row must survive
    assert services.due_ids() == [Notification.objects.get().pk]
    from apps.notifications.tasks import sweep_due_notifications

    assert sweep_due_notifications() == 1  # eager in tests: delivers inline
    assert Notification.objects.get().status == NotificationStatus.SENT


def test_dispatch_failure_does_not_break_the_request(flow, acme, django_capture_on_commit_callbacks):
    wo = flow.scheduled()
    with mock.patch("apps.notifications.tasks.deliver_notification.delay", side_effect=ConnectionError("redis down")):
        with django_capture_on_commit_callbacks(execute=True):
            response = flow.mgr.post(acme.url(f"work-orders/{wo['id']}/assign/"), {"technician": str(acme.tech.pk)})
    assert response.status_code == 200
    assert Notification.objects.get().status == NotificationStatus.PENDING


def test_logs_do_not_contain_addresses(flow, caplog):
    flow.assigned()
    n = Notification.objects.get()
    with mock.patch("apps.notifications.services.send_mail", side_effect=ConnectionError("smtp down")):
        services.deliver(n.pk)
    assert n.recipient_email not in caplog.text


def test_invoice_issue_emails_the_customer_when_known(flow, acme):
    flow.customer.email = "jane@doe.test"
    flow.customer.save()
    flow.issued_invoice()
    n = Notification.objects.get(kind=NotificationKind.INVOICE_ISSUED)
    assert n.recipient_email == "jane@doe.test" and "INV-1001" in n.subject and "194.50" in n.body


def test_list_is_managers_only(flow, acme):
    flow.assigned()
    assert acme.client(acme.tech).get(acme.url("notifications/")).status_code == 403
    assert flow.mgr.get(acme.url("notifications/?status=pending")).json()["count"] == 1


def test_disabled_email_is_recorded_as_not_sent(flow, settings):
    # With EMAIL_BACKEND=disabled nothing leaves the server, so the record must not say "sent".
    settings.EMAIL_BACKEND = services.EMAIL_DISABLED
    flow.assigned()
    n = Notification.objects.get()
    assert services.deliver(n.pk) == "not_sent"
    n.refresh_from_db()
    assert n.status == NotificationStatus.NOT_SENT and n.sent_at is None and len(mail.outbox) == 0
    assert services.deliver(n.pk) == "skipped"  # final, like sent
