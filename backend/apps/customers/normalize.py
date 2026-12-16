import re

_SPACES = re.compile(r"\s+")
_PHONE_ALLOWED = re.compile(r"^\+?[0-9]{6,20}$")


def clean_text(value: str) -> str:
    """Trim and collapse internal whitespace."""
    return _SPACES.sub(" ", value or "").strip()


def normalize_phone(value: str) -> str:
    """Strip formatting characters; keep a leading +. Raises ValueError if it isn't a phone number."""
    raw = (value or "").strip()
    if not raw:
        return ""
    plus = raw.startswith("+")
    digits = re.sub(r"[\s().\-/]", "", raw.lstrip("+"))
    candidate = ("+" if plus else "") + digits
    if not _PHONE_ALLOWED.match(candidate):
        raise ValueError("Enter a valid phone number (6–20 digits, optional leading +).")
    return candidate
