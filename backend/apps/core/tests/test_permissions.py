"""Role permissions inside one tenant (security.md T4–T6)."""

import pytest

from apps.identity.models import Membership, Role

MANAGER_ONLY_GETS = [
    "customers/",
    "service-requests/",
    "estimates/",
    "members/",
    "audit-events/",
    "overview/",
    "service-categories/",
]


@pytest.mark.parametrize("path", MANAGER_ONLY_GETS)
def test_technician_cannot_read_business_wide_data(acme, path):
    response = acme.client(acme.tech).get(acme.url(path))
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "permission_denied"


@pytest.mark.parametrize("path", MANAGER_ONLY_GETS)
def test_managers_can_read_business_wide_data(acme, path):
    assert acme.client(acme.manager).get(acme.url(path)).status_code == 200


def test_technician_cannot_create_customers_or_requests(acme):
    tech = acme.client(acme.tech)
    assert tech.post(acme.url("customers/"), {"name": "X"}).status_code == 403
    assert tech.post(acme.url("service-requests/"), {}).status_code == 403


def test_technician_lists_only_own_jobs(flow, acme):
    mine = flow.assigned(technician=acme.tech)
    flow.assigned(technician=acme.tech2)
    flow.work_order()  # unassigned draft
    ids = [w["id"] for w in acme.client(acme.tech).get(acme.url("work-orders/")).json()["results"]]
    assert ids == [mine["id"]]
    assert acme.client(acme.manager).get(acme.url("work-orders/")).json()["count"] == 3


def test_technician_cannot_dispatch(flow, acme):
    wo = flow.assigned(technician=acme.tech)
    tech = acme.client(acme.tech)
    assert tech.post(acme.url(f"work-orders/{wo['id']}/assign/"), {"technician": str(acme.tech2.pk)}).status_code == 403
    assert tech.post(acme.url(f"work-orders/{wo['id']}/unassign/")).status_code == 403
    assert tech.post(acme.url(f"work-orders/{wo['id']}/cancel/"), {"reason": "x"}).status_code == 403


def test_only_owner_manages_memberships_and_settings(acme):
    from conftest import make_user

    make_user("new@person.test", "New Person")
    mgr = acme.client(acme.manager)
    assert mgr.post(acme.url("members/"), {"email": "new@person.test", "role": "technician"}).status_code == 403
    assert mgr.patch(acme.url(f"members/{acme.manager.pk}/"), {"role": "owner"}).status_code == 403
    assert mgr.patch(acme.url(), {"name": "Renamed"}).status_code == 403

    owner = acme.client(acme.owner)
    response = owner.post(acme.url("members/"), {"email": "NEW@person.test", "role": "technician"})
    assert response.status_code == 201 and response.json()["user"]["full_name"] == "New Person"
    assert owner.post(acme.url("members/"), {"email": "new@person.test", "role": "manager"}).status_code == 409
    assert owner.post(acme.url("members/"), {"email": "nobody@nowhere.test", "role": "manager"}).status_code == 400
    assert owner.patch(acme.url(), {"default_tax_rate": "7.5"}).json()["default_tax_rate"] == "7.50"


def test_last_owner_cannot_be_demoted_or_deactivated(acme):
    owner = acme.client(acme.owner)
    response = owner.patch(acme.url(f"members/{acme.owner.pk}/"), {"role": "manager"})
    assert response.status_code == 400 and "owner" in response.json()["error"]["message"]
    assert owner.patch(acme.url(f"members/{acme.owner.pk}/"), {"is_active": False}).status_code == 400
    owner.patch(acme.url(f"members/{acme.manager.pk}/"), {"role": "owner"})
    assert owner.patch(acme.url(f"members/{acme.owner.pk}/"), {"role": "manager"}).status_code == 200


def test_technician_with_open_jobs_cannot_be_deactivated(flow, acme):
    flow.assigned(technician=acme.tech)
    response = acme.client(acme.owner).patch(acme.url(f"members/{acme.tech.pk}/"), {"is_active": False})
    assert response.status_code == 400 and "Reassign" in response.json()["error"]["message"]
    assert Membership.objects.get(pk=acme.tech.pk).is_active


def test_membership_changes_are_audited(acme):
    from apps.audit.models import AuditEvent

    acme.client(acme.owner).patch(acme.url(f"members/{acme.tech2.pk}/"), {"role": Role.MANAGER})
    event = AuditEvent.objects.get(action="membership.updated")
    assert event.changes == {"role": {"from": "technician", "to": "manager"}}
    assert event.actor_id == acme.owner_user.pk
