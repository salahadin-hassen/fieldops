from django.db import models, transaction


class NumberSequence(models.Model):
    """Per-organization counters for human-facing numbers (SR-1001, EST-1001, WO-1001)."""

    organization = models.ForeignKey("identity.Organization", on_delete=models.CASCADE, related_name="+")
    kind = models.CharField(max_length=16)
    last_value = models.PositiveIntegerField(default=1000)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["organization", "kind"], name="uniq_sequence_per_org_kind")]

    def __str__(self) -> str:
        return f"{self.kind}:{self.last_value}"

    @classmethod
    def next(cls, organization, kind: str) -> int:
        """Allocate the next number. Must be called inside the caller's transaction so a rollback
        also rolls back the allocation (numbers stay gap-free in the common case)."""
        assert transaction.get_connection().in_atomic_block, "NumberSequence.next requires a transaction"
        cls.objects.get_or_create(organization=organization, kind=kind)
        seq = cls.objects.select_for_update().get(organization=organization, kind=kind)
        seq.last_value += 1
        seq.save(update_fields=["last_value"])
        return seq.last_value


class IdempotencyRecord(models.Model):
    """Remembers the response to a client-keyed request so a retry replays it (ADR-0009)."""

    organization = models.ForeignKey("identity.Organization", on_delete=models.CASCADE, related_name="+")
    user = models.ForeignKey("identity.User", on_delete=models.CASCADE, related_name="+")
    key = models.CharField(max_length=100)
    endpoint = models.CharField(max_length=200, help_text="Method and route template the key was used on.")
    request_hash = models.CharField(max_length=64)
    response_status = models.PositiveSmallIntegerField()
    response_body = models.JSONField()
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["organization", "user", "key"], name="uniq_idempotency_key"),
        ]

    def __str__(self) -> str:
        return f"{self.endpoint} {self.key}"
