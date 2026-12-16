"""The trigram indexes must match the SQL Django actually emits, or they are dead weight."""

import pytest
from django.db import connection

from apps.customers.models import Customer
from apps.servicedesk.models import ServiceRequest


def _plan(queryset) -> str:
    sql, params = queryset.query.sql_with_params()
    with connection.cursor() as cursor:
        cursor.execute("SET LOCAL enable_seqscan = off")  # tiny test tables: force the planner's hand
        cursor.execute(f"EXPLAIN {sql}", params)
        return "\n".join(row[0] for row in cursor.fetchall())


@pytest.mark.parametrize(
    "queryset,index",
    [
        (lambda: Customer.objects.filter(name__icontains="jan"), "customer_name_trgm"),
        (lambda: Customer.objects.filter(company_name__icontains="cool"), "customer_company_trgm"),
        (lambda: Customer.objects.filter(email__icontains="doe@"), "customer_email_trgm"),
        (lambda: Customer.objects.filter(phone__contains="5550"), "customer_phone_trgm"),
        (lambda: ServiceRequest.objects.filter(title__icontains="leak"), "request_title_trgm"),
    ],
)
def test_substring_search_uses_trigram_index(db, queryset, index):
    assert index in _plan(queryset())
