import pytest

from apps.customers.normalize import normalize_phone


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("(555) 010-2000", "5550102000"),
        ("+44 20 7946 0958", "+442079460958"),
        ("555.010.2000", "5550102000"),
        ("", ""),
    ],
)
def test_phone_normalization(raw, expected):
    assert normalize_phone(raw) == expected


@pytest.mark.parametrize("raw", ["call me", "12", "+1-555-CALL-NOW"])
def test_phone_rejects_garbage(raw):
    with pytest.raises(ValueError):
        normalize_phone(raw)


def test_create_validates_and_normalizes(acme):
    mgr = acme.client(acme.manager)
    bad = mgr.post(acme.url("customers/"), {"name": "   ", "email": "not-an-email", "phone": "call me"})
    assert bad.status_code == 400
    assert set(bad.json()["error"]["fields"]) == {"name", "email", "phone"}


def test_search_by_name_email_and_phone_digits(acme):
    mgr = acme.client(acme.manager)
    mgr.post(acme.url("customers/"), {"name": "Jane Doe", "email": "jane@doe.test", "phone": "555-010-2000"})
    mgr.post(acme.url("customers/"), {"name": "Bob Builder", "company_name": "Builder Ltd"})

    def names(query):
        return [c["name"] for c in mgr.get(acme.url(f"customers/?search={query}")).json()["results"]]

    assert names("jane") == ["Jane Doe"]
    assert names("doe.test") == ["Jane Doe"]
    assert names("(555) 010") == ["Jane Doe"]
    assert names("builder ltd") == ["Bob Builder"]
    assert names("zzz") == []


def test_archived_customers_are_hidden_and_cannot_raise_requests(flow, acme):
    flow.mgr.patch(acme.url(f"customers/{flow.customer.pk}/"), {"is_archived": True})
    assert flow.mgr.get(acme.url("customers/")).json()["count"] == 0
    assert flow.mgr.get(acme.url("customers/?archived=true")).json()["count"] == 1
    response = flow.mgr.post(
        acme.url("service-requests/"),
        {
            "customer": str(flow.customer.pk),
            "location": str(flow.location.pk),
            "title": "x",
            "description": "y",
        },
    )
    assert response.status_code == 400


def test_locations(flow, acme):
    url = acme.url(f"customers/{flow.customer.pk}/locations/")
    created = flow.mgr.post(
        url, {"label": "Cabin", "address_line1": "9 Lake Rd", "city": "Pinewood", "access_notes": "Key under mat"}
    )
    assert created.status_code == 201
    duplicate = flow.mgr.post(url, {"label": "cabin", "address_line1": "x", "city": "y"})
    assert duplicate.status_code == 400 and "label" in duplicate.json()["error"]["fields"]
    loc_id = created.json()["id"]
    updated = flow.mgr.patch(f"{url}{loc_id}/", {"city": "Pine Wood"})
    assert updated.status_code == 200 and updated.json()["one_line"] == "9 Lake Rd, Pine Wood"
    customer = flow.mgr.get(acme.url(f"customers/{flow.customer.pk}/")).json()
    assert [loc["label"] for loc in customer["locations"]] == ["Cabin", "Home"]


def test_initial_location_only_on_create(flow, acme):
    response = flow.mgr.patch(
        acme.url(f"customers/{flow.customer.pk}/"),
        {
            "initial_location": {"label": "x", "address_line1": "x", "city": "x"},
        },
        format="json",
    )
    assert response.status_code == 400


def test_customer_history_filters(flow, acme):
    flow.work_order()
    other_customer_flow_request = flow.mgr.post(acme.url("customers/"), {"name": "Other"}).json()
    sr = flow.mgr.get(acme.url(f"service-requests/?customer={flow.customer.pk}")).json()
    wo = flow.mgr.get(acme.url(f"work-orders/?customer={flow.customer.pk}")).json()
    assert sr["count"] == 1 and wo["count"] == 1
    assert flow.mgr.get(acme.url(f"work-orders/?customer={other_customer_flow_request['id']}")).json()["count"] == 0
