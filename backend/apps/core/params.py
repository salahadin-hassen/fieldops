import uuid

from rest_framework.exceptions import ValidationError


def uuid_param(params, name: str) -> uuid.UUID | None:
    """Parse an optional UUID query parameter; malformed values are a 400, not a silent no-op."""
    value = params.get(name)
    if not value:
        return None
    try:
        return uuid.UUID(value)
    except ValueError as exc:
        raise ValidationError({name: ["Must be a valid UUID."]}) from exc
