from celery import shared_task

from . import services


@shared_task(name="notifications.deliver", ignore_result=True, acks_late=True)
def deliver_notification(notification_id: str) -> str:
    # No Celery-level autoretry: the row's attempts/next_attempt_at are the single retry
    # mechanism, driven by the sweeper, so there is exactly one source of truth.
    return services.deliver(notification_id)


@shared_task(name="notifications.sweep", ignore_result=True)
def sweep_due_notifications() -> int:
    ids = services.due_ids()
    for notification_id in ids:
        deliver_notification.delay(str(notification_id))
    return len(ids)
