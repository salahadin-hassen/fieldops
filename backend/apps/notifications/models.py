import uuid

from django.db import models
from django.db.models import Q


class NotificationStatus(models.TextChoices):
    PENDING = "pending", "Pending"
    SENT = "sent", "Sent"
    FAILED = "failed", "Failed"
    # Email is turned off on this server (EMAIL_BACKEND=disabled): nothing left the building.
    NOT_SENT = "not_sent", "Not sent (email off)"


class NotificationKind(models.TextChoices):
    WORK_ORDER_ASSIGNED = "work_order_assigned", "Job assigned"
    WORK_ORDER_UNASSIGNED = "work_order_unassigned", "Job unassigned"
    WORK_ORDER_REWORK = "work_order_rework", "Job sent back for rework"
    WORK_ORDER_READY_FOR_REVIEW = "work_order_ready_for_review", "Job ready for review"
    ESTIMATE_DECIDED = "estimate_decided", "Estimate decision recorded"
    INVOICE_ISSUED = "invoice_issued", "Invoice issued"
    INVITATION = "invitation", "Team invitation"


class Notification(models.Model):
    """Transactional outbox row (ADR-0006). Written in the same transaction as the business
    change; delivery happens later and only delivery is ever retried."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey("identity.Organization", on_delete=models.PROTECT, related_name="+")
    kind = models.CharField(max_length=40, choices=NotificationKind.choices)
    dedupe_key = models.CharField(
        max_length=200, help_text="Identifies the business event; the same event never queues twice."
    )
    recipient_membership = models.ForeignKey(
        "identity.Membership", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    recipient_email = models.EmailField()
    subject = models.CharField(max_length=200)
    body = models.TextField()
    target_type = models.CharField(max_length=40)
    target_id = models.UUIDField()
    status = models.CharField(max_length=10, choices=NotificationStatus.choices, default=NotificationStatus.PENDING)
    attempts = models.PositiveSmallIntegerField(default=0)
    next_attempt_at = models.DateTimeField()
    last_error = models.CharField(max_length=500, blank=True)
    sent_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(fields=["organization", "dedupe_key"], name="uniq_notification_event"),
            models.CheckConstraint(condition=Q(status__in=NotificationStatus.values), name="notification_status_valid"),
            models.CheckConstraint(
                condition=~Q(status="sent") | Q(sent_at__isnull=False), name="notification_sent_has_timestamp"
            ),
        ]
        indexes = [
            # The sweeper's query: due pending rows.
            models.Index(fields=["status", "next_attempt_at"], name="notification_due_idx"),
            models.Index(fields=["organization", "status", "-created_at"]),
        ]

    def __str__(self) -> str:
        return f"{self.kind} -> {self.status}"
