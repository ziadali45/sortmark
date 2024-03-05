"""Typed errors raised by Sortmark domain and store code.

Every failure a caller can act on is a ``SortmarkError`` subclass with a
stable machine-readable ``code``. Bare ``assert`` is never used for
control flow in this package.
"""

from __future__ import annotations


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
