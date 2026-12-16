import json
import logging

from apps.core.logging import JsonFormatter


def test_health_endpoints(client, db):
    assert client.get("/healthz").json() == {"status": "ok"}
    assert client.get("/readyz").json() == {"status": "ok", "database": "ok"}


def test_request_id_is_echoed_or_generated(client, db):
    rid = "6f1c1a3e-5b7b-4b8e-9a51-0b8a1d2f3c4d"
    assert client.get("/healthz", HTTP_X_REQUEST_ID=rid)["X-Request-ID"] == rid
    generated = client.get("/healthz", HTTP_X_REQUEST_ID="<script>")["X-Request-ID"]
    assert generated != "<script>" and len(generated) == 36


def test_access_log_has_route_template_not_query_or_pii(flow, acme, caplog):
    with caplog.at_level(logging.INFO, logger="fieldops.request"):
        flow.mgr.get(acme.url("customers/?search=jane%40doe.test"))
    record = next(r for r in caplog.records if r.name == "fieldops.request")
    line = JsonFormatter().format(record)
    payload = json.loads(line)
    assert payload["route"] == "api/v1/orgs/<slug:org_slug>/customers/"
    assert payload["status"] == 200 and payload["org_id"] == str(acme.organization.pk)
    assert "jane" not in line and "search" not in line


def test_error_envelope_shape(flow, acme):
    body = flow.mgr.post(acme.url("customers/"), {"name": ""}).json()
    assert set(body) == {"error"}
    assert set(body["error"]) == {"code", "message", "fields"}
    assert body["error"]["code"] == "validation_error"
    not_found = flow.mgr.get(acme.url("customers/00000000-0000-0000-0000-000000000000/")).json()
    assert not_found["error"]["code"] == "not_found"


def test_openapi_schema_is_served(client, db):
    response = client.get("/api/schema/")
    assert response.status_code == 200
    assert b"/api/v1/orgs/{org_slug}/work-orders/{id}/assign/" in response.content
