"""Member invitations (Milestone 3)."""

import hashlib
import threading
from datetime import timedelta

import pytest
from django.core import mail
from django.db import connection
from django.utils import timezone
from rest_framework.test import APIClient

from apps.audit.models import AuditEvent
from apps.identity.models import Invitation, Membership
from apps.notifications.models import Notification, NotificationKind
from conftest import PASSWORD, Org, make_user


def invite(acme, email="new@person.test", role="technician"):
    response = acme.client(acme.owner).post(acme.url("invitations/"), {"email": email, "role": role})
    assert response.status_code == 201, response.json()
    data = response.json()
    return data, data["invite_url"].rsplit("/invite/", 1)[1]


def as_user(user) -> APIClient:
    client = APIClient()
    client.force_authenticate(user)
    return client


def test_invite_then_accept_with_an_existing_account(acme):
    person = make_user("new@person.test", "New Person")
    data, token = invite(acme, email="NEW@Person.test")
    assert data["email"] == "new@person.test" and data["status"] == "pending"
    preview = APIClient().get(f"/api/v1/invitations/{token}/").json()
    assert preview["organization_name"] == "Acme Cooling" and preview["has_account"] is True
    response = as_user(person).post(f"/api/v1/invitations/{token}/accept/")
    assert response.status_code == 200 and response.json()["role"] == "technician"
    assert Membership.objects.get(organization=acme.organization, user=person).is_active
    # Single use.
    assert as_user(person).post(f"/api/v1/invitations/{token}/accept/").status_code == 404
    assert APIClient().get(f"/api/v1/invitations/{token}/").status_code == 404
    event = AuditEvent.objects.get(action="membership.added")
    assert event.changes == {"role": "technician", "via": "invitation"}


def test_sign_up_through_an_invitation_joins_without_a_new_org(acme):
    _, token = invite(acme, email="fresh@person.test", role="manager")
    client = APIClient()
    response = client.post(
        "/api/v1/auth/signup/",
        {"full_name": "Fresh Person", "password": PASSWORD, "invitation_token": token, "email": "attacker@evil.test"},
    )
    assert response.status_code == 201, response.json()
    [membership] = response.json()["memberships"]
    assert membership["organization"]["slug"] == acme.slug and membership["role"] == "manager"
    # The email comes from the invitation, never from the request body.
    assert response.json()["user"]["email"] == "fresh@person.test"
    assert client.get("/api/v1/auth/me/").status_code == 200  # signed in


def test_sign_up_with_invitation_refuses_existing_account(acme):
    make_user("taken@person.test")
    _, token = invite(acme, email="taken@person.test")
    response = APIClient().post(
        "/api/v1/auth/signup/", {"full_name": "X", "password": PASSWORD, "invitation_token": token}
    )
    assert response.status_code == 400 and response.json()["error"]["code"] == "account_exists"


def test_link_only_works_for_the_invited_email(acme):
    _, token = invite(acme, email="right@person.test")
    wrong = make_user("wrong@person.test")
    response = as_user(wrong).post(f"/api/v1/invitations/{token}/accept/")
    assert response.status_code == 400 and response.json()["error"]["code"] == "invitation_email_mismatch"
    assert not Membership.objects.filter(user=wrong).exists()


def test_response_does_not_reveal_whether_an_email_is_registered(acme):
    make_user("known@person.test")
    known, _ = invite(acme, email="known@person.test")
    unknown, _ = invite(acme, email="unknown@person.test")
    strip = lambda d: {k for k in d if k not in ("id", "email", "created_at", "expires_at", "invite_url")}  # noqa: E731
    assert strip(known) == strip(unknown)
    assert {k: known[k] for k in strip(known)} == {k: unknown[k] for k in strip(unknown)}


def test_existing_member_and_duplicate_pending_invites_are_refused(acme):
    owner = acme.client(acme.owner)
    member = owner.post(acme.url("invitations/"), {"email": acme.tech.user.email, "role": "technician"})
    assert member.status_code == 409
    data, _ = invite(acme)
    again = owner.post(acme.url("invitations/"), {"email": "new@person.test", "role": "manager"})
    assert again.status_code == 409 and again.json()["error"]["existing_id"] == data["id"]


def test_only_a_hash_is_stored_and_the_sent_email_loses_the_link(acme, django_capture_on_commit_callbacks):
    with django_capture_on_commit_callbacks(execute=True):
        data, token = invite(acme)
    invitation = Invitation.objects.get(pk=data["id"])
    assert invitation.token_hash == hashlib.sha256(token.encode()).hexdigest()
    assert token not in str(Invitation.objects.filter(pk=data["id"]).values().first())
    [email] = mail.outbox
    assert email.to == ["new@person.test"] and f"/invite/{token}" in email.body
    stored = Notification.objects.get(kind=NotificationKind.INVITATION)
    assert token not in stored.body and "[link removed after sending]" in stored.body
    assert "invite_url" not in acme.client(acme.owner).get(acme.url("invitations/")).json()["results"][0]


def test_resend_rotates_the_token_and_revoke_kills_it(acme):
    owner = acme.client(acme.owner)
    data, old = invite(acme)
    resent = owner.post(acme.url(f"invitations/{data['id']}/resend/")).json()
    new = resent["invite_url"].rsplit("/invite/", 1)[1]
    assert new != old and resent["sent_count"] == 2
    assert APIClient().get(f"/api/v1/invitations/{old}/").status_code == 404
    assert APIClient().get(f"/api/v1/invitations/{new}/").status_code == 200
    assert Notification.objects.filter(kind=NotificationKind.INVITATION).count() == 2
    assert owner.post(acme.url(f"invitations/{data['id']}/revoke/")).json()["status"] == "revoked"
    assert APIClient().get(f"/api/v1/invitations/{new}/").status_code == 404
    assert owner.post(acme.url(f"invitations/{data['id']}/resend/")).status_code == 409
    # A revoked invitation frees the email for a new one.
    invite(acme)


def test_expired_links_fail_and_can_be_replaced(acme):
    data, token = invite(acme)
    Invitation.objects.filter(pk=data["id"]).update(expires_at=timezone.now() - timedelta(minutes=1))
    assert APIClient().get(f"/api/v1/invitations/{token}/").status_code == 404
    listed = acme.client(acme.owner).get(acme.url("invitations/")).json()["results"][0]
    assert listed["status"] == "expired"
    replacement, _ = invite(acme)
    assert replacement["id"] != data["id"]


def test_invalid_and_guessed_tokens_look_the_same(acme):
    for token in ("x" * 43, "not-a-real-token", "a"):
        response = APIClient().get(f"/api/v1/invitations/{token}/")
        assert response.status_code == 404 and "not valid" in response.json()["error"]["message"]


def test_accept_needs_sign_in_and_csrf(acme):
    _, token = invite(acme)
    assert APIClient().post(f"/api/v1/invitations/{token}/accept/").status_code in (401, 403)
    person = make_user("new@person.test")
    client = APIClient(enforce_csrf_checks=True)
    client.login(email=person.email, password=PASSWORD)
    assert client.post(f"/api/v1/invitations/{token}/accept/").status_code == 403  # no CSRF token


def test_reactivates_a_former_member_with_the_invited_role(acme):
    acme.tech.is_active = False
    acme.tech.save()
    _, token = invite(acme, email=acme.tech.user.email, role="manager")
    as_user(acme.tech.user).post(f"/api/v1/invitations/{token}/accept/")
    acme.tech.refresh_from_db()
    assert acme.tech.is_active and acme.tech.role == "manager"


def test_invitations_are_tenant_scoped(acme, rival):
    data, _ = invite(acme)
    rival_owner = rival.client(rival.owner)
    assert rival_owner.post(f"/api/v1/orgs/{rival.slug}/invitations/{data['id']}/revoke/").status_code == 404
    assert rival_owner.post(acme.url(f"invitations/{data['id']}/revoke/")).status_code == 404


def test_sending_invites_is_rate_limited(acme, monkeypatch):
    from rest_framework.throttling import SimpleRateThrottle

    monkeypatch.setitem(SimpleRateThrottle.THROTTLE_RATES, "invitation_send", "3/hour")  # restored after the test
    owner = acme.client(acme.owner)
    codes = [
        owner.post(acme.url("invitations/"), {"email": f"p{i}@x.test", "role": "technician"}).status_code
        for i in range(4)
    ]
    assert codes == [201, 201, 201, 429]
    assert owner.get(acme.url("invitations/")).status_code == 200  # listing isn't limited


@pytest.mark.concurrency
@pytest.mark.django_db(transaction=True)
def test_concurrent_accept_and_revoke_leave_one_consistent_outcome():
    org = Org("Race Co")
    person = make_user("racer@person.test")
    _, token = invite(org, email="racer@person.test")
    invitation_id = Invitation.objects.get().pk
    barrier = threading.Barrier(2)
    results = {}

    def accept():
        try:
            barrier.wait(timeout=5)
            results["accept"] = as_user(person).post(f"/api/v1/invitations/{token}/accept/").status_code
        finally:
            connection.close()

    def revoke():
        try:
            barrier.wait(timeout=5)
            results["revoke"] = org.client(org.owner).post(org.url(f"invitations/{invitation_id}/revoke/")).status_code
        finally:
            connection.close()

    threads = [threading.Thread(target=accept), threading.Thread(target=revoke)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=20)
    invitation = Invitation.objects.get()
    joined = Membership.objects.filter(organization=org.organization, user=person).exists()
    assert (results["accept"], results["revoke"]) in ((200, 409), (404, 200))
    assert joined == (invitation.accepted_at is not None) and (invitation.revoked_at is None) == joined
