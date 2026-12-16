from django.core.management import call_command

from apps.billing.models import Invoice, InvoiceStatus
from apps.identity.models import Organization
from apps.workorders.models import TimeOff, WorkOrder, WorkOrderStatus


def test_demo_seed_covers_every_screen_and_is_safe_to_rerun(db, capsys):
    call_command("seed_demo", password="demo-passphrase-123")
    org = Organization.objects.get(slug="demo-northwind")
    assert "(Demo)" in org.name
    assert set(Invoice.objects.filter(organization=org).values_list("status", flat=True)) == {
        InvoiceStatus.ISSUED,
        InvoiceStatus.PAID,
    }
    assert WorkOrder.objects.filter(organization=org, status=WorkOrderStatus.CLOSED).count() == 1
    assert TimeOff.objects.filter(organization=org).count() == 1
    assert all(u.endswith("@demo.fieldops.invalid") for u in org.memberships.values_list("user__email", flat=True))
    call_command("seed_demo", password="demo-passphrase-123")
    assert "already exists" in capsys.readouterr().out
    assert Organization.objects.filter(slug__startswith="demo-northwind").count() == 1
