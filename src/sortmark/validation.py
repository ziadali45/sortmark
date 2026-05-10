"""Typed errors and field validators shared by every entity spec.

Every failure a caller can act on is a ``SortmarkError`` subclass
with a stable machine-readable ``code``. Bare ``assert`` is never
used for control flow in this package. Validators raise
:class:`ValidationError` with the field name in the message and
return the cleaned value, so specs stay declarative.
"""

import re
from datetime import date, datetime, timedelta


class SortmarkError(ValueError):
    """Base class for all expected, caller-visible failures.

    A ``ValueError`` subclass so library callers that guard against
    bad values catch typed Sortmark failures too, while the CLI
    catches this class first and prints the stable ``code``.
    """

    code = "sortmark_error"

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message

    def to_dict(self) -> dict[str, str]:
        return {"error": self.code, "message": self.message}


class ValidationError(SortmarkError):
    """A field value failed validation before any write happened."""

    code = "validation_error"


class NotFoundError(SortmarkError):
    """The requested record does not exist."""

    code = "not_found"


class ConflictError(SortmarkError):
    """The write conflicts with existing state (uniqueness, state)."""

    code = "conflict"


class TransitionError(ConflictError):
    """A state-machine transition that is not allowed from here."""

    code = "invalid_transition"


class AuthorizationError(SortmarkError):
    """The actor lacks the permission the operation requires."""

    code = "not_authorized"


class IntegrityError(SortmarkError):
    """Stored data failed an integrity check on read or import."""

    code = "integrity_error"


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


def parse_date(field: str, value: object) -> date:
    """Validate an ISO date and return it as a ``date``."""
    return date.fromisoformat(require_date(field, value))


def add_days(field: str, value: object, days: int) -> str:
    """ISO date ``days`` after ``value``; negative moves backwards."""
    if isinstance(days, bool) or not isinstance(days, int):
        raise ValidationError("days must be an integer")
    return (parse_date(field, value) + timedelta(days=days)).isoformat()


def days_between(start_field: str, start: object, end_field: str, end: object) -> int:
    """Whole days from ``start`` to ``end``; negative when reversed."""
    return (parse_date(end_field, end) - parse_date(start_field, start)).days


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


def require_month(month: str | None) -> None:
    """Optional report month filter, strict ``YYYY-MM`` when given."""
    if month is None:
        return
    parts = month.split("-")
    if len(parts) != 2 or len(parts[0]) != 4 or len(parts[1]) != 2:
        raise ValidationError(f"month must be YYYY-MM, got {month}")
    if not parts[0].isdigit() or not parts[1].isdigit() or not 1 <= int(parts[1]) <= 12:
        raise ValidationError(f"month must be YYYY-MM, got {month}")
