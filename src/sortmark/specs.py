"""Declarative entity specifications.

A spec names a table, its fields (with validators), an optional
unique code field, reference fields pointing at other entities, and
an optional state machine. The record engine and the CLI are both
driven from specs, so a new entity is data, not copied code.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

from sortmark.errors import ValidationError

Validator = Callable[[str, object], object]


@dataclass(frozen=True)
class FieldSpec:
    name: str
    validator: Validator
    required: bool = True
    default: object = None
    reference: str | None = None  # entity name this field points at
    cli_type: type = str


@dataclass(frozen=True)
class EntitySpec:
    name: str  # singular, e.g. "facility"
    table: str
    fields: tuple[FieldSpec, ...]
    code_field: str | None = "code"
    # Nearly every entity carries a status column driven by the
    # transition machine, so "status" is the default; a spec with
    # no lifecycle opts out explicitly with status_field=None.
    status_field: str | None = "status"
    transitions: dict[str, tuple[str, ...]] = field(default_factory=dict)
    order_by: str = "id"

    def field(self, name: str) -> FieldSpec:
        for spec in self.fields:
            if spec.name == name:
                return spec
        raise ValidationError(f"{self.name} has no field {name}")

    def field_names(self) -> tuple[str, ...]:
        return tuple(spec.name for spec in self.fields)

    def allowed_transitions(self, current: str) -> tuple[str, ...]:
        return self.transitions.get(current, ())


class SpecRegistry:
    """All entity specs, keyed by singular name, in insert order."""

    def __init__(self) -> None:
        self._specs: dict[str, EntitySpec] = {}

    def register(self, spec: EntitySpec) -> EntitySpec:
        if spec.name in self._specs:
            raise ValidationError(f"duplicate entity spec {spec.name}")
        self._specs[spec.name] = spec
        return spec

    def get(self, name: str) -> EntitySpec:
        try:
            return self._specs[name]
        except KeyError:
            raise ValidationError(f"unknown entity {name}") from None

    def names(self) -> tuple[str, ...]:
        return tuple(self._specs)

    def all(self) -> tuple[EntitySpec, ...]:
        return tuple(self._specs.values())
