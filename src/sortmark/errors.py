"""Typed errors, now defined with the validators that raise them.

The error classes live in :mod:`sortmark.validation`; this module
re-exports them for callers that have not moved yet.
"""

from sortmark.validation import (
    AuthorizationError,
    ConflictError,
    IntegrityError,
    NotFoundError,
    SortmarkError,
    TransitionError,
    ValidationError,
)

__all__ = [
    "AuthorizationError",
    "ConflictError",
    "IntegrityError",
    "NotFoundError",
    "SortmarkError",
    "TransitionError",
    "ValidationError",
]
