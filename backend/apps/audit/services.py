from typing import Any

from django.db import transaction

from .models import AuditEvent


def record(membership, action: str, target, *, label: str = "", changes: dict[str, Any] | None = None) -> AuditEvent:
    """Write an audit event in the caller's transaction (so it commits or rolls back with the change)."""
    assert transaction.get_connection().in_atomic_block, "audit.record must run inside the business transaction"
    return AuditEvent.objects.create(
        organization_id=membership.organization_id,
        actor_id=membership.user_id,
        actor_name=membership.user.full_name or membership.user.email,
        action=action,
        target_type=target._meta.model_name,
        target_id=target.pk,
        target_label=label or str(getattr(target, "reference", "")) or "",
        changes=_jsonable(changes or {}),
    )


def _jsonable(value):
    if isinstance(value, dict):
        return {k: _jsonable(v) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [_jsonable(v) for v in value]
    if value is None or isinstance(value, bool | int | float | str):
        return value
    return str(value)
