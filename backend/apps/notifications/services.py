"""Notification outbox: enqueue in the business transaction, deliver after commit (ADR-0006).

Business code calls the event helpers below (assigned, ready_for_review, ...). Each writes a
Notification row whose dedupe_key names the business event, so calling a helper twice for the
same event (or a retried business transaction) cannot queue a second message.
"""

import logging
import re
from datetime import timedelta

from django.conf import settings
from django.core.mail import send_mail
from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.identity.models import Membership, Role

from .models import Notification, NotificationKind, NotificationStatus

logger = logging.getLogger("fieldops.notifications")

MAX_ATTEMPTS = 5
BACKOFF_SECONDS = (30, 120, 600, 1800)  # after attempts 1..4; the 5th failure is terminal


def backoff(attempts: int) -> timedelta:
    return timedelta(seconds=BACKOFF_SECONDS[min(attempts, len(BACKOFF_SECONDS)) - 1])


def _enqueue(*, organization, kind, dedupe_key, email, subject, body, target, membership=None) -> Notification | None:
    assert transaction.get_connection().in_atomic_block, "enqueue inside the business transaction"
    if not email:
        return None
    try:
        with transaction.atomic():
            notification = Notification.objects.create(
                organization=organization,
                kind=kind,
                dedupe_key=dedupe_key,
                recipient_membership=membership,
                recipient_email=email,
                subject=subject,
                body=body,
                target_type=target._meta.model_name,
                target_id=target.pk,
                next_attempt_at=timezone.now(),
            )
    except IntegrityError:
        return None  # this event was already queued
    transaction.on_commit(lambda: _dispatch(notification.pk))
    return notification


def _dispatch(notification_id) -> None:
    """Hand the row to the worker. If the broker is down the row stays pending and the sweeper
    picks it up, so a Redis outage can delay a notification but never lose one."""
    from .tasks import deliver_notification

    try:
        deliver_notification.delay(str(notification_id))
    except Exception:  # noqa: BLE001 - broker failure must not break the committed request
        logger.warning("notification_dispatch_deferred", extra={"notification_id": str(notification_id)})


def _app_url(path: str) -> str:
    return f"{settings.APP_BASE_URL.rstrip('/')}{path}"


# --- Business events --------------------------------------------------------------------------


def work_order_assigned(work_order, technician: Membership, assignment_id) -> None:
    org = work_order.organization
    _enqueue(
        organization=org,
        kind=NotificationKind.WORK_ORDER_ASSIGNED,
        membership=technician,
        dedupe_key=f"work_order_assigned:{assignment_id}",
        email=technician.user.email,
        target=work_order,
        subject=f"New job {work_order.reference}: {work_order.title}",
        body=(
            f"You have been assigned {work_order.reference} ({work_order.title}).\n"
            f"When: {work_order.scheduled_start:%a %d %b %H:%M}–{work_order.scheduled_end:%H:%M} UTC\n"
            f"Details: {_app_url(f'/o/{org.slug}/work-orders/{work_order.pk}')}"
        ),
    )


def work_order_unassigned(work_order, technician: Membership, assignment_id) -> None:
    org = work_order.organization
    _enqueue(
        organization=org,
        kind=NotificationKind.WORK_ORDER_UNASSIGNED,
        membership=technician,
        dedupe_key=f"work_order_unassigned:{assignment_id}",
        email=technician.user.email,
        target=work_order,
        subject=f"{work_order.reference} is no longer assigned to you",
        body=f"{work_order.reference} ({work_order.title}) has been reassigned or removed from your schedule.",
    )


def work_order_ready_for_review(work_order, transition_id) -> None:
    org = work_order.organization
    managers = Membership.objects.filter(
        organization=org, is_active=True, role__in=[Role.OWNER, Role.MANAGER]
    ).select_related("user")
    for manager in managers:
        _enqueue(
            organization=org,
            kind=NotificationKind.WORK_ORDER_READY_FOR_REVIEW,
            membership=manager,
            dedupe_key=f"work_order_ready_for_review:{transition_id}:{manager.pk}",
            email=manager.user.email,
            target=work_order,
            subject=f"{work_order.reference} is ready for review",
            body=(
                f"{work_order.assigned_technician.user.full_name} submitted {work_order.reference} "
                f"({work_order.title}) for review.\n{_app_url(f'/o/{org.slug}/work-orders/{work_order.pk}')}"
            ),
        )


def work_order_rework(work_order, transition_id, reason: str) -> None:
    org = work_order.organization
    technician = work_order.assigned_technician
    _enqueue(
        organization=org,
        kind=NotificationKind.WORK_ORDER_REWORK,
        membership=technician,
        dedupe_key=f"work_order_rework:{transition_id}",
        email=technician.user.email,
        target=work_order,
        subject=f"{work_order.reference} needs more work",
        body=f"Reason: {reason}\n{_app_url(f'/o/{org.slug}/work-orders/{work_order.pk}')}",
    )


def estimate_decided(estimate, decision) -> None:
    creator = estimate.created_by
    org = estimate.organization
    _enqueue(
        organization=org,
        kind=NotificationKind.ESTIMATE_DECIDED,
        membership=creator,
        dedupe_key=f"estimate_decided:{decision.pk}",
        email=creator.user.email,
        target=estimate,
        subject=f"{estimate.reference} was {decision.outcome} by the customer",
        body=(
            f"{decision.decided_by_name} {decision.outcome} {estimate.reference} ({decision.method.replace('_', ' ')})."
        ),
    )


def invoice_issued(invoice, total) -> None:
    org = invoice.organization
    _enqueue(
        organization=org,
        kind=NotificationKind.INVOICE_ISSUED,
        dedupe_key=f"invoice_issued:{invoice.pk}",
        email=invoice.bill_to_email,
        target=invoice,
        subject=f"Invoice {invoice.reference} from {org.name}",
        body=(
            f"Hello {invoice.bill_to_name},\n\nInvoice {invoice.reference} for {total} is due on "
            f"{invoice.due_date:%d %B %Y}.\n\n{org.name}"
        ),
    )


def invitation_sent(invitation, token: str) -> None:
    org = invitation.organization
    inviter = invitation.invited_by.user.full_name
    _enqueue(
        organization=org,
        kind=NotificationKind.INVITATION,
        dedupe_key=f"invitation:{invitation.pk}:{invitation.sent_count}",
        email=invitation.email,
        target=invitation,
        subject=f"{inviter} invited you to {org.name} on FieldOps",
        body=(
            f"{inviter} invited you to join {org.name} on FieldOps as a {invitation.get_role_display().lower()}.\n\n"
            f"Accept the invitation: {_app_url(f'/invite/{token}')}\n\n"
            f"The link works once and expires on {invitation.expires_at:%d %B %Y}. "
            "If you weren't expecting this, you can ignore it."
        ),
    )


# Invitation links are credentials. Once the email is out, the stored copy loses the token.
EMAIL_DISABLED = "django.core.mail.backends.dummy.EmailBackend"
_SECRET_LINK = re.compile(r"/invite/[A-Za-z0-9_\-]+")


# --- Delivery ---------------------------------------------------------------------------------


def deliver(notification_id) -> str:
    """Attempt delivery once. Safe to call any number of times, concurrently: the row lock and
    status check mean at most one attempt is in flight and a sent row is never re-sent."""
    with transaction.atomic():
        notification = (
            Notification.objects.select_for_update(skip_locked=True)
            .filter(pk=notification_id, status=NotificationStatus.PENDING)
            .first()
        )
        if notification is None:
            return "skipped"  # already sent/failed, or another worker holds it
        notification.attempts += 1
        if settings.EMAIL_BACKEND == EMAIL_DISABLED:
            # Record honestly that nothing was sent, rather than "sent" to a backend that discards.
            notification.status = NotificationStatus.NOT_SENT
            notification.last_error = "Email is turned off on this server."
            notification.body = _SECRET_LINK.sub("/invite/[link removed]", notification.body)
            notification.save(update_fields=["attempts", "status", "last_error", "body"])
            logger.info(
                "notification_not_sent", extra={"notification_id": str(notification.pk), "kind": notification.kind}
            )
            return "not_sent"
        try:
            send_mail(
                notification.subject,
                notification.body,
                settings.DEFAULT_FROM_EMAIL,
                [notification.recipient_email],
                fail_silently=False,
            )
        except Exception as exc:  # noqa: BLE001 - any transport error is a failed attempt
            notification.last_error = f"{exc.__class__.__name__}: {exc}"[:500]
            if notification.attempts >= MAX_ATTEMPTS:
                notification.status = NotificationStatus.FAILED
            else:
                notification.next_attempt_at = timezone.now() + backoff(notification.attempts)
            notification.save(update_fields=["attempts", "last_error", "status", "next_attempt_at"])
            # Kind and id only: never the address or the body.
            logger.warning(
                "notification_failed",
                extra={
                    "notification_id": str(notification.pk),
                    "kind": notification.kind,
                    "attempts": notification.attempts,
                    "terminal": notification.status == NotificationStatus.FAILED,
                },
            )
            return "failed" if notification.status == NotificationStatus.FAILED else "retry"
        notification.status = NotificationStatus.SENT
        notification.sent_at = timezone.now()
        notification.last_error = ""
        notification.body = _SECRET_LINK.sub("/invite/[link removed after sending]", notification.body)
        notification.save(update_fields=["attempts", "status", "sent_at", "last_error", "body"])
        logger.info("notification_sent", extra={"notification_id": str(notification.pk), "kind": notification.kind})
        return "sent"


def due_ids(limit: int = 200) -> list:
    return list(
        Notification.objects.filter(status=NotificationStatus.PENDING, next_attempt_at__lte=timezone.now())
        .order_by("next_attempt_at")
        .values_list("pk", flat=True)[:limit]
    )


@transaction.atomic
def retry(membership, notification: Notification) -> Notification:
    """Manually re-queue a failed notification (dead-letter recovery)."""
    from apps.audit.services import record
    from apps.core.errors import InvalidTransition

    notification = Notification.objects.select_for_update().get(
        pk=notification.pk, organization=membership.organization
    )
    if notification.status != NotificationStatus.FAILED:
        raise InvalidTransition("Only failed notifications can be retried.")
    notification.status = NotificationStatus.PENDING
    notification.attempts = 0
    notification.next_attempt_at = timezone.now()
    notification.save(update_fields=["status", "attempts", "next_attempt_at"])
    record(membership, "notification.retried", notification, label=notification.get_kind_display())
    transaction.on_commit(lambda: _dispatch(notification.pk))
    return notification
