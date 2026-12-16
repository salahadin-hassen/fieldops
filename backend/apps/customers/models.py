import uuid

from django.db import models
from django.db.models import Q

from apps.core.indexes import trigram


class Customer(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey("identity.Organization", on_delete=models.PROTECT, related_name="customers")
    name = models.CharField(max_length=150)
    company_name = models.CharField(max_length=150, blank=True)
    email = models.EmailField(blank=True)
    phone = models.CharField(max_length=32, blank=True, help_text="Normalized: digits with optional leading +.")
    notes = models.TextField(blank=True)
    is_archived = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]
        indexes = [
            models.Index(fields=["organization", "name"]),
            models.Index(fields=["organization", "email"]),
            models.Index(fields=["organization", "phone"]),
            trigram("name", "customer_name_trgm"),
            trigram("company_name", "customer_company_trgm"),
            trigram("email", "customer_email_trgm"),
            trigram("phone", "customer_phone_trgm", case_insensitive=False),  # digits, plain LIKE
        ]
        constraints = [
            models.CheckConstraint(condition=~Q(name=""), name="customer_name_not_blank"),
        ]

    def __str__(self) -> str:
        return self.name

    @property
    def reference(self) -> str:
        return self.name


class ServiceLocation(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey("identity.Organization", on_delete=models.PROTECT, related_name="+")
    customer = models.ForeignKey(Customer, on_delete=models.PROTECT, related_name="locations")
    label = models.CharField(max_length=80, help_text='e.g. "Head office", "Warehouse 2"')
    address_line1 = models.CharField(max_length=200)
    address_line2 = models.CharField(max_length=200, blank=True)
    city = models.CharField(max_length=100)
    region = models.CharField(max_length=100, blank=True)
    postal_code = models.CharField(max_length=20, blank=True)
    access_notes = models.TextField(blank=True, help_text="Gate codes, parking, site contact.")
    is_archived = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["label"]
        indexes = [models.Index(fields=["organization", "customer"])]
        constraints = [
            models.UniqueConstraint(fields=["customer", "label"], name="uniq_location_label_per_customer"),
        ]

    def __str__(self) -> str:
        return f"{self.label}: {self.address_line1}, {self.city}"

    @property
    def one_line(self) -> str:
        parts = [self.address_line1, self.address_line2, self.city, self.region, self.postal_code]
        return ", ".join(p for p in parts if p)
