"""Shared field-spec builders used by every domain module."""

from __future__ import annotations

from functools import partial

from sortmark.specs import FieldSpec
from sortmark.validation import require_choice, require_int


def ref_field(name: str, entity: str) -> FieldSpec:
    """A required foreign-key field referencing another entity."""
    return FieldSpec(name, partial(require_int, minimum=1), reference=entity, cli_type=int)


def optional_ref_field(name: str, entity: str) -> FieldSpec:
    """An optional foreign-key field; omitted means NULL."""
    return FieldSpec(
        name,
        partial(require_int, minimum=1),
        required=False,
        default=None,
        reference=entity,
        cli_type=int,
    )


def status_field(choices: tuple[str, ...], default: str) -> FieldSpec:
    return FieldSpec(
        "status",
        partial(require_choice, choices=choices),
        required=False,
        default=default,
    )
