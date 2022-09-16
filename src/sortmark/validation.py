"""Field validators shared by every entity spec.

Validators raise :class:`ValidationError` with the field name in the
message and return the cleaned value, so specs stay declarative.
"""

from __future__ import annotations

import re
from datetime import date, datetime

from sortmark.errors import ValidationError

_CODE_RE = re.compile(r"^[A-Z0-9][A-Z0-9_-]{0,31}$")
_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")


def require_text(field: str, value: object, *, max_len: int = 200) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValidationError(f"{field} must be a non-empty string")
    cleaned = value.strip()
    if len(cleaned) > max_len:
        raise ValidationError(f"{field} must be at most {max_len} characters")
    return cleaned


def optional_text(field: str, value: object, *, max_len: int = 500) -> str:
    if value is None:
        return ""
    if not isinstance(value, str):
        raise ValidationError(f"{field} must be a string")
    cleaned = value.strip()
    if len(cleaned) > max_len:
        raise ValidationError(f"{field} must be at most {max_len} characters")
    return cleaned


def require_code(field: str, value: object) -> str:
    text = require_text(field, value, max_len=32).upper()
    if not _CODE_RE.match(text):
        raise ValidationError(f"{field} must match [A-Z0-9][A-Z0-9_-]{{0,31}}")
    return text


def require_slug(field: str, value: object) -> str:
    text = require_text(field, value, max_len=64).lower()
    if not _SLUG_RE.match(text):
        raise ValidationError(f"{field} must be a lowercase slug")
    return text


def require_int(
    field: str, value: object, *, minimum: int | None = None, maximum: int | None = None
) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValidationError(f"{field} must be an integer")
    if minimum is not None and value < minimum:
        raise ValidationError(f"{field} must be at least {minimum}")
    if maximum is not None and value > maximum:
        raise ValidationError(f"{field} must be at most {maximum}")
    return value


def require_choice(field: str, value: object, choices: tuple[str, ...]) -> str:
    text = require_text(field, value, max_len=64)
    if text not in choices:
        raise ValidationError(f"{field} must be one of {', '.join(choices)}")
    return text


def require_date(field: str, value: object) -> str:
    text = require_text(field, value, max_len=10)
    try:
        parsed = date.fromisoformat(text)
    except ValueError:
        raise ValidationError(f"{field} must be an ISO date (YYYY-MM-DD)") from None
    return parsed.isoformat()


def require_datetime(field: str, value: object) -> str:
    text = require_text(field, value, max_len=32)
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        raise ValidationError(f"{field} must be an ISO datetime") from None
    return parsed.isoformat(timespec="seconds")


def require_percent_bp(field: str, value: object) -> int:
    """Basis points: 0..10000 where 10000 is 100.00%."""
    return require_int(field, value, minimum=0, maximum=10_000)


def require_cents(field: str, value: object) -> int:
    return require_int(field, value, minimum=0)


def require_kg(field: str, value: object) -> int:
    return require_int(field, value, minimum=0)
