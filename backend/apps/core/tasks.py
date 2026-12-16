from datetime import timedelta

from celery import shared_task
from django.utils import timezone

from .models import IdempotencyRecord

# Clients retry within seconds or minutes; a day-old key is never replayed in practice. 30 days
# leaves room for investigating a disputed payment from the stored response.
IDEMPOTENCY_RETENTION = timedelta(days=30)


@shared_task(name="core.purge_idempotency_records", ignore_result=True)
def purge_idempotency_records() -> int:
    cutoff = timezone.now() - IDEMPOTENCY_RETENTION
    deleted, _ = IdempotencyRecord.objects.filter(created_at__lt=cutoff).delete()
    return deleted
