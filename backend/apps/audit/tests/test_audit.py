"""Audit log is append-only (security.md T14)."""

import pytest
from django.db import DatabaseError, connection, transaction

from apps.audit.models import AuditEvent


def test_model_refuses_update_and_delete(flow):
    flow.request()
    event = AuditEvent.objects.first()
    event.action = "tampered"
    with pytest.raises(RuntimeError):
        event.save()
    with pytest.raises(RuntimeError):
        event.delete()


def test_database_trigger_blocks_bulk_update_and_delete(flow):
    flow.request()
    with pytest.raises(DatabaseError, match="append-only"), transaction.atomic():
        AuditEvent.objects.update(action="tampered")
    with pytest.raises(DatabaseError, match="append-only"), transaction.atomic():
        AuditEvent.objects.all().delete()
    with pytest.raises(DatabaseError, match="append-only"), transaction.atomic(), connection.cursor() as cursor:
        cursor.execute("DELETE FROM audit_auditevent")
    assert not AuditEvent.objects.filter(action="tampered").exists()


def test_api_is_read_only(flow, acme):
    flow.request()
    event_id = AuditEvent.objects.first().pk
    assert flow.mgr.post(acme.url("audit-events/"), {"action": "fake"}).status_code == 405
    assert flow.mgr.patch(acme.url(f"audit-events/{event_id}/"), {"action": "fake"}).status_code in (404, 405)
    assert flow.mgr.delete(acme.url(f"audit-events/{event_id}/")).status_code in (404, 405)


def test_events_roll_back_with_the_business_change(acme):
    from apps.customers.services import create_customer

    with pytest.raises(ZeroDivisionError), transaction.atomic():
        create_customer(acme.manager, name="Ghost")
        1 / 0  # noqa: B018
    assert not AuditEvent.objects.filter(action="customer.created").exists()


def test_customer_audit_does_not_copy_pii(flow, acme):
    flow.mgr.patch(acme.url(f"customers/{flow.customer.pk}/"), {"phone": "+1 555 999 8888", "email": "new@mail.test"})
    event = AuditEvent.objects.get(action="customer.updated")
    assert event.changes == {"fields": ["email", "phone"]}
    assert "555" not in str(event.changes) and "new@mail" not in str(event.changes)


def test_filter_by_target(flow, acme):
    wo = flow.assigned()
    events = flow.mgr.get(acme.url(f"audit-events/?target_id={wo['id']}")).json()["results"]
    assert {e["action"] for e in events} == {"work_order.created", "work_order.schedule", "work_order.assign"}
    assert flow.mgr.get(acme.url("audit-events/?target_id=not-a-uuid")).status_code == 400
