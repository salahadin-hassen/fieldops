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


def test_failed_logins_are_limited_per_account_across_ips(acme):
    from conftest import PASSWORD

    def attempt(ip, password="wrong-password-x", email="manager@acmecooling.test"):  # noqa: S107
        return APIClient(REMOTE_ADDR=ip).post("/api/v1/auth/login/", {"email": email, "password": password})

    # Ten different IPs, so the per-IP throttle never fires.
    assert [attempt(f"10.0.0.{i}").status_code for i in range(10)] == [400] * 10
    blocked = attempt("10.0.1.1", password=PASSWORD)  # even the right password, from a fresh IP
    assert blocked.status_code == 429 and "this account" in blocked.json()["error"]["message"]
    # Other accounts are unaffected, and unknown emails behave exactly the same way.
    assert attempt("10.0.1.2", password=PASSWORD, email="owner@acmecooling.test").status_code == 200
    unknown = [attempt(f"10.0.2.{i}", email="nobody@nowhere.test").status_code for i in range(11)]
    assert unknown == [400] * 10 + [429]


def test_successful_login_resets_the_account_counter(acme):
    from conftest import PASSWORD

    def attempt(ip, password):
        return APIClient(REMOTE_ADDR=ip).post(
            "/api/v1/auth/login/", {"email": "manager@acmecooling.test", "password": password}
        )

    for i in range(9):
        attempt(f"10.1.0.{i}", "wrong-password-x")
    assert attempt("10.1.1.1", PASSWORD).status_code == 200
    assert [attempt(f"10.1.2.{i}", "wrong-password-x").status_code for i in range(10)] == [400] * 10
