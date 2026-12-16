"""Authentication, sessions and CSRF (security.md T8–T10)."""

import pytest
from rest_framework.test import APIClient

from conftest import PASSWORD


def login(client, email, password=PASSWORD):
    return client.post("/api/v1/auth/login/", {"email": email, "password": password})


def test_login_returns_memberships_and_rotates_session(acme):
    client = APIClient()
    client.get("/api/v1/auth/csrf/")
    response = login(client, "MANAGER@acmecooling.test")
    assert response.status_code == 200
    body = response.json()
    assert body["user"]["email"] == "manager@acmecooling.test"
    assert [m["organization"]["slug"] for m in body["memberships"]] == [acme.slug]
    assert body["memberships"][0]["role"] == "manager"
    assert client.get("/api/v1/auth/me/").status_code == 200


def test_bad_credentials_do_not_reveal_whether_the_account_exists(acme):
    wrong_password = login(APIClient(), "manager@acmecooling.test", "nope-nope-nope")
    unknown_user = login(APIClient(), "ghost@acmecooling.test", "nope-nope-nope")
    assert wrong_password.status_code == unknown_user.status_code == 400
    assert wrong_password.json() == unknown_user.json()
    assert wrong_password.json()["error"]["code"] == "invalid_credentials"


def test_inactive_user_cannot_log_in(acme):
    acme.manager.user.is_active = False
    acme.manager.user.save()
    assert login(APIClient(), "manager@acmecooling.test").status_code == 400


def test_logout_ends_the_session(acme):
    client = APIClient()
    login(client, "manager@acmecooling.test")
    assert client.post("/api/v1/auth/logout/").status_code == 204
    assert client.get("/api/v1/auth/me/").status_code == 401
    assert client.get(acme.url("customers/")).json()["error"]["code"] == "not_authenticated"


def test_csrf_is_enforced_for_session_requests(acme):
    client = APIClient(enforce_csrf_checks=True)
    client.get("/api/v1/auth/csrf/")
    token = client.cookies["csrftoken"].value
    no_header = login(client, "manager@acmecooling.test")  # login CSRF
    assert no_header.status_code == 403 and no_header.json()["error"]["code"] == "csrf_failed"
    response = client.post(
        "/api/v1/auth/login/", {"email": "manager@acmecooling.test", "password": PASSWORD}, HTTP_X_CSRFTOKEN=token
    )
    assert response.status_code == 200
    token = client.cookies["csrftoken"].value  # rotated on login
    forged = client.post(acme.url("customers/"), {"name": "CSRF victim"})
    assert forged.status_code == 403 and forged.json()["error"]["code"] == "csrf_failed"
    ok = client.post(acme.url("customers/"), {"name": "Real"}, HTTP_X_CSRFTOKEN=token)
    assert ok.status_code == 201


def test_login_is_rate_limited(acme, settings):
    client = APIClient()
    statuses = [login(client, "manager@acmecooling.test", "wrong-password-x").status_code for _ in range(11)]
    assert statuses[:10] == [400] * 10
    assert statuses[10] == 429
    throttled = login(client, "manager@acmecooling.test")
    assert throttled.json()["error"]["code"] == "throttled" and "Retry-After" in throttled


def test_signup_creates_owner_and_organization(db):
    client = APIClient()
    response = client.post(
        "/api/v1/auth/signup/",
        {
            "full_name": "Sam Rivera",
            "email": "Sam@Rivera.test",
            "password": "a-long-unique-passphrase",
            "organization_name": "Rivera HVAC",
        },
    )
    assert response.status_code == 201
    membership = response.json()["memberships"][0]
    assert membership["role"] == "owner" and membership["organization"]["slug"] == "rivera-hvac"
    categories = client.get("/api/v1/orgs/rivera-hvac/service-categories/").json()
    assert {c["name"] for c in categories} == {"Installation", "Repair", "Maintenance", "Inspection"}
    duplicate = APIClient().post(
        "/api/v1/auth/signup/",
        {
            "full_name": "X",
            "email": "sam@rivera.test",
            "password": "a-long-unique-passphrase",
            "organization_name": "Rivera HVAC",
        },
    )
    assert duplicate.status_code == 400 and "email" in duplicate.json()["error"]["fields"]


@pytest.mark.parametrize("password", ["short", "password1234", "12345678901"])
def test_signup_rejects_weak_passwords(db, password):
    response = APIClient().post(
        "/api/v1/auth/signup/",
        {
            "full_name": "Weak",
            "email": "weak@x.test",
            "password": password,
            "organization_name": "Weak Co",
        },
    )
    assert response.status_code == 400 and "password" in response.json()["error"]["fields"]


def test_passwords_are_hashed(acme):
    assert not acme.manager.user.password.startswith(PASSWORD)
    assert acme.manager.user.check_password(PASSWORD)
