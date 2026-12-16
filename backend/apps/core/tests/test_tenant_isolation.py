"""Tenant isolation (security.md T1–T3). The sweep walks the URL configuration, so a newly added
tenant route is covered automatically, and fails if it is not built on OrgScopedMixin."""

import re
import uuid

import pytest
from django.urls import URLPattern, URLResolver, get_resolver

from apps.core.tenancy import OrgScopedMixin
from apps.customers.models import Customer
from apps.workorders.models import WorkOrder
from conftest import Flow

PARAM = re.compile(r"<(?:\w+:)?(\w+)>|\(\?P<(\w+)>[^)]*\)")


def _walk(patterns, prefix=""):
    for p in patterns:
        route = prefix + str(p.pattern).lstrip("^").rstrip("$").replace("\\.", ".")
        if isinstance(p, URLResolver):
            yield from _walk(p.url_patterns, route)
        elif isinstance(p, URLPattern):
            yield route, p.callback


def tenant_routes():
    routes = []
    for route, callback in _walk(get_resolver().url_patterns):
        if "<slug:org_slug>" not in route or "format" in route:
            continue
        routes.append((route, callback))
    return routes


def fill(route: str, slug: str, pk: str) -> str:
    def sub(match):
        name = match.group(1) or match.group(2)
        return slug if name == "org_slug" else pk

    return "/" + PARAM.sub(sub, route)


def view_class(callback):
    return getattr(callback, "cls", None) or getattr(callback, "view_class", None)


def test_sweep_finds_the_tenant_api():
    routes = [r for r, _ in tenant_routes()]
    assert len(routes) >= 30
    assert any("work-orders" in r and "assign" in r for r in routes)


@pytest.mark.parametrize("route,callback", tenant_routes(), ids=lambda v: v if isinstance(v, str) else "")
def test_every_tenant_route_is_org_scoped(route, callback):
    assert issubclass(view_class(callback), OrgScopedMixin), f"{route} is not built on OrgScopedMixin"


def test_non_member_gets_404_on_every_tenant_route_and_method(acme, rival):
    flow = Flow(acme)
    wo = flow.assigned()
    outsider = rival.client(rival.owner)
    checked = 0
    for route, _ in tenant_routes():
        url = fill(route, acme.slug, wo["id"])
        for method in ("get", "post", "patch", "delete"):
            response = getattr(outsider, method)(url, {}, format="json")
            # 404 from membership resolution; 405 only where the method does not exist at all.
            assert response.status_code in (404, 405), f"{method.upper()} {url} -> {response.status_code}"
            if response.status_code == 404:
                assert response.json()["error"]["code"] == "not_found"
                checked += 1
    assert checked > 40


def test_unauthenticated_gets_401_everywhere(acme):
    from rest_framework.test import APIClient

    anonymous = APIClient()
    for route, _ in tenant_routes():
        response = anonymous.get(fill(route, acme.slug, str(uuid.uuid4())))
        assert response.status_code in (401, 405), route


def test_member_of_both_orgs_sees_each_separately(acme, rival):
    from apps.identity.models import Membership, Role

    Membership.objects.create(organization=rival.organization, user=acme.manager.user, role=Role.MANAGER)
    Flow(acme).request()
    client = acme.client(acme.manager)
    assert client.get(acme.url("service-requests/")).json()["count"] == 1
    assert client.get(rival.url("service-requests/")).json()["count"] == 0


def test_objects_of_another_org_are_404_under_own_slug(acme, rival):
    """IDOR: a rival member who knows acme's UUIDs, using their *own* org slug."""
    flow = Flow(acme)
    wo = flow.in_progress()
    est_id = str(WorkOrder.objects.get(pk=wo["id"]).estimate_id)
    sr_id = wo["service_request"]["id"]
    rival_mgr = rival.client(rival.manager)
    for path in (
        f"customers/{flow.customer.pk}/",
        f"service-requests/{sr_id}/",
        f"service-requests/{sr_id}/timeline/",
        f"estimates/{est_id}/",
        f"work-orders/{wo['id']}/",
    ):
        assert rival_mgr.get(rival.url(path)).status_code == 404, path
    for path, body in (
        (f"work-orders/{wo['id']}/pause/", {"reason": "x"}),
        (f"estimates/{est_id}/revise/", {}),
        (f"service-requests/{sr_id}/cancel/", {"reason": "x"}),
        (f"customers/{flow.customer.pk}/locations/", {"label": "x", "address_line1": "x", "city": "x"}),
    ):
        assert rival_mgr.post(rival.url(path), body).status_code == 404, path
    assert rival_mgr.patch(rival.url(f"customers/{flow.customer.pk}/"), {"name": "pwned"}).status_code == 404
    rival_owner = rival.client(rival.owner)
    assert rival_owner.patch(rival.url(f"members/{acme.tech.pk}/"), {"role": "owner"}).status_code == 404
    assert Customer.objects.get(pk=flow.customer.pk).name == "Jane Doe"


def test_foreign_ids_in_request_bodies_are_rejected(acme, rival):
    """IDOR through foreign keys: rival cannot attach acme objects to its own records."""
    acme_flow, rival_flow = Flow(acme), Flow(rival)
    rival_mgr = rival_flow.mgr

    response = rival_mgr.post(
        rival.url("service-requests/"),
        {
            "customer": str(acme_flow.customer.pk),
            "location": str(acme_flow.location.pk),
            "title": "x",
            "description": "y",
        },
    )
    assert response.status_code == 400
    assert set(response.json()["error"]["fields"]) == {"customer", "location"}

    acme_sr = acme_flow.request()
    assert rival_mgr.post(rival.url("estimates/"), {"service_request": acme_sr["id"]}).status_code == 400

    wo = rival_flow.scheduled()
    response = rival_mgr.post(rival.url(f"work-orders/{wo['id']}/assign/"), {"technician": str(acme.tech.pk)})
    assert response.status_code == 400 and "technician" in response.json()["error"]["fields"]


def test_client_cannot_choose_the_organization(acme, rival):
    response = acme.client(acme.manager).post(
        acme.url("customers/"), {"name": "Bob", "organization": str(rival.organization.pk)}
    )
    assert response.status_code == 201
    assert Customer.objects.get(pk=response.json()["id"]).organization_id == acme.organization.pk


def test_deactivated_member_loses_access_immediately(acme):
    client = acme.client(acme.manager)
    assert client.get(acme.url("customers/")).status_code == 200
    acme.manager.is_active = False
    acme.manager.save()
    assert client.get(acme.url("customers/")).status_code == 404
