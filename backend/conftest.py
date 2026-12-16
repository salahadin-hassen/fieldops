"""Shared fixtures. Tests run against real PostgreSQL (constraints under test are PG features)."""

from datetime import timedelta
from decimal import Decimal

import pytest
from django.core.cache import cache
from django.utils import timezone
from rest_framework.test import APIClient

from apps.customers.models import Customer, ServiceLocation
from apps.identity.models import Membership, Role, User
from apps.identity.services import create_organization

PASSWORD = "correct-horse-battery-9"  # noqa: S105 - test fixture


@pytest.fixture(autouse=True)
def _fast_tests(settings):
    # Production uses PBKDF2; tests create dozens of users, so use a fast hasher here only.
    settings.PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
    settings.LOGGING_CONFIG = None


@pytest.fixture(autouse=True)
def _clear_cache():
    cache.clear()  # throttle counters live in the cache
    yield


def make_user(email: str, name: str = "") -> User:
    return User.objects.create_user(email=email, password=PASSWORD, full_name=name or email.split("@")[0].title())


class Org:
    """A tenant with an owner, a manager and two technicians."""

    def __init__(self, name: str):
        key = name.lower().replace(" ", "")
        self.owner_user = make_user(f"owner@{key}.test", f"{name} Owner")
        self.owner = create_organization(self.owner_user, name=name)
        self.organization = self.owner.organization
        self.slug = self.organization.slug
        self.manager = self._member(f"manager@{key}.test", Role.MANAGER, f"{name} Manager")
        self.tech = self._member(f"tech@{key}.test", Role.TECHNICIAN, f"{name} Tech")
        self.tech2 = self._member(f"tech2@{key}.test", Role.TECHNICIAN, f"{name} Tech Two")

    def _member(self, email, role, name) -> Membership:
        return Membership.objects.create(organization=self.organization, user=make_user(email, name), role=role)

    def client(self, membership: Membership) -> APIClient:
        client = APIClient()
        client.force_authenticate(membership.user)
        return client

    def url(self, path: str = "") -> str:
        return f"/api/v1/orgs/{self.slug}/{path}"


@pytest.fixture
def acme(db) -> Org:
    return Org("Acme Cooling")


@pytest.fixture
def rival(db) -> Org:
    return Org("Rival Repairs")


def create_customer(org: Org, name="Jane Doe") -> tuple[Customer, ServiceLocation]:
    customer = Customer.objects.create(organization=org.organization, name=name, phone="+15550001111")
    location = ServiceLocation.objects.create(
        organization=org.organization, customer=customer, label="Home", address_line1="1 Main St", city="Springfield"
    )
    return customer, location


class Flow:
    """Drives the Milestone 1 workflow through the API, for tests that need a job in a given state."""

    def __init__(self, org: Org):
        self.org = org
        self.mgr = org.client(org.manager)
        self.customer, self.location = create_customer(org)

    def request(self, **extra) -> dict:
        response = self.mgr.post(
            self.org.url("service-requests/"),
            {
                "customer": str(self.customer.pk),
                "location": str(self.location.pk),
                "title": "AC not cooling",
                "description": "Unit blows warm air.",
                "priority": "high",
                **extra,
            },
        )
        assert response.status_code == 201, response.json()
        return response.json()

    def approved_estimate(self) -> dict:
        sr = self.request()
        est = self.mgr.post(self.org.url("estimates/"), {"service_request": sr["id"]}).json()
        url = self.org.url(f"estimates/{est['id']}/")
        assert (
            self.mgr.post(
                url + "lines/", {"kind": "labor", "description": "Diagnose", "quantity": "2", "unit_price": "85.00"}
            ).status_code
            == 201
        )
        assert (
            self.mgr.post(
                url + "lines/", {"kind": "material", "description": "Capacitor", "quantity": "1", "unit_price": "24.50"}
            ).status_code
            == 201
        )
        assert self.mgr.post(url + "submit/").status_code == 200
        response = self.mgr.post(url + "approve/", {"decided_by_name": "Jane Doe", "method": "phone"})
        assert response.status_code == 200, response.json()
        return response.json()

    def work_order(self) -> dict:
        est = self.approved_estimate()
        response = self.mgr.post(self.org.url(f"estimates/{est['id']}/convert/"))
        assert response.status_code == 201, response.json()
        return response.json()

    def scheduled(self, start=None, hours=2) -> dict:
        wo = self.work_order()
        start = start or (timezone.now() + timedelta(days=1)).replace(minute=0, second=0, microsecond=0)
        response = self.mgr.post(
            self.org.url(f"work-orders/{wo['id']}/schedule/"),
            {
                "scheduled_start": start.isoformat(),
                "scheduled_end": (start + timedelta(hours=hours)).isoformat(),
            },
        )
        assert response.status_code == 200, response.json()
        return response.json()

    def assigned(self, technician=None, **kw) -> dict:
        wo = self.scheduled(**kw)
        technician = technician or self.org.tech
        response = self.mgr.post(self.org.url(f"work-orders/{wo['id']}/assign/"), {"technician": str(technician.pk)})
        assert response.status_code == 200, response.json()
        return response.json()

    def in_progress(self, **kw) -> dict:
        wo = self.assigned(**kw)
        tech = self.org.client(kw.get("technician") or self.org.tech)
        response = tech.post(self.org.url(f"work-orders/{wo['id']}/start/"))
        assert response.status_code == 200, response.json()
        return response.json()

    def completed(self, **kw) -> dict:
        wo = self.in_progress(**kw)
        tech = self.org.client(kw.get("technician") or self.org.tech)
        url = self.org.url(f"work-orders/{wo['id']}/")
        assert (
            tech.post(
                url + "labor/", {"work_date": str(timezone.localdate()), "hours": "2", "description": "Repair"}
            ).status_code
            == 201
        )
        assert tech.post(url + "submit/", {"completion_notes": "Done"}).status_code == 200
        response = self.mgr.post(url + "approve/")
        assert response.status_code == 200, response.json()
        return response.json()

    def issued_invoice(self, **kw) -> dict:
        wo = self.completed(**kw)
        inv = self.mgr.post(self.org.url("invoices/"), {"work_order": wo["id"]})
        assert inv.status_code == 201, inv.json()
        response = self.mgr.post(self.org.url(f"invoices/{inv.json()['id']}/issue/"))
        assert response.status_code == 200, response.json()
        return response.json()

    def pay(self, invoice: dict, amount: str, key: str | None = None):
        import uuid as _uuid

        return self.mgr.post(
            self.org.url(f"invoices/{invoice['id']}/payments/"),
            {"amount": amount, "method": "check", "reference": "1042", "received_on": str(timezone.localdate())},
            HTTP_IDEMPOTENCY_KEY=key or str(_uuid.uuid4()),
        )


@pytest.fixture
def flow(acme) -> Flow:
    return Flow(acme)


D = Decimal
