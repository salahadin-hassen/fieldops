from django.db import transaction

from apps.audit.services import record

from .models import Customer, ServiceLocation

_TRACKED = ("name", "company_name", "email", "phone", "notes", "is_archived")


@transaction.atomic
def create_customer(membership, *, initial_location: dict | None = None, **fields) -> Customer:
    customer = Customer.objects.create(organization=membership.organization, **fields)
    if initial_location:
        ServiceLocation.objects.create(organization=membership.organization, customer=customer, **initial_location)
    record(membership, "customer.created", customer)
    return customer


@transaction.atomic
def update_customer(membership, customer: Customer, **fields) -> Customer:
    customer = Customer.objects.select_for_update().get(pk=customer.pk, organization=membership.organization)
    # Only field *names* go into the audit log for contact fields: the log must not become a
    # second, uncontrolled copy of customer PII.
    changed = [k for k, v in fields.items() if k in _TRACKED and getattr(customer, k) != v]
    for key, value in fields.items():
        setattr(customer, key, value)
    customer.save()
    if changed:
        record(membership, "customer.updated", customer, changes={"fields": changed})
    return customer


@transaction.atomic
def add_location(membership, customer: Customer, **fields) -> ServiceLocation:
    location = ServiceLocation.objects.create(organization=membership.organization, customer=customer, **fields)
    record(membership, "customer.location_added", customer, changes={"location": location.label})
    return location


@transaction.atomic
def update_location(membership, location: ServiceLocation, **fields) -> ServiceLocation:
    for key, value in fields.items():
        setattr(location, key, value)
    location.save()
    record(membership, "customer.location_updated", location.customer, changes={"location": location.label})
    return location
