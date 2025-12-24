"""Declarative entity specifications and shared field builders.

A spec names a table, its fields (with validators), an optional
unique code field, reference fields pointing at other entities, and
an optional state machine. The record engine and the CLI are both
driven from specs, so a new entity is data, not copied code. The
field builders below keep declarations short and consistent: every
code field validates the same way, every kilogram field is a
non-negative integer CLI flag, and so on. Adding a field kind here
is the one place its validation and CLI type are decided.
"""

from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from functools import partial

from sortmark.errors import ValidationError
from sortmark.validation import (
    optional_text,
    require_cents,
    require_choice,
    require_code,
    require_date,
    require_int,
    require_kg,
    require_percent_bp,
    require_text,
)

Validator = Callable[[str, object], object]
Transitions = dict[str, tuple[str, ...]]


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
    transitions: Transitions = field(default_factory=dict)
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


class Registry:
    """All entity specs, keyed by singular name, in insert order."""

    def __init__(self) -> None:
        self._specs: dict[str, EntitySpec] = {}

    def register(self, spec: EntitySpec) -> EntitySpec:
        if spec.name in self._specs:
            raise ValidationError(f"duplicate entity spec {spec.name}")
        self._specs[spec.name] = spec
        return spec

    def register_all(self, specs: Iterable[EntitySpec]) -> None:
        """Register one domain module's whole spec tuple."""
        for spec in specs:
            self.register(spec)

    def get(self, name: str) -> EntitySpec:
        try:
            return self._specs[name]
        except KeyError:
            raise ValidationError(f"unknown entity {name}") from None

    def names(self) -> tuple[str, ...]:
        return tuple(self._specs)

    def all(self) -> tuple[EntitySpec, ...]:
        return tuple(self._specs.values())


# Migration alias; callers move to Registry and this is removed.
SpecRegistry = Registry


def code_field() -> FieldSpec:
    """The unique human code every entity carries."""
    return FieldSpec("code", require_code)


def text_field(name: str) -> FieldSpec:
    return FieldSpec(name, require_text)


def optional_text_field(name: str) -> FieldSpec:
    return FieldSpec(name, optional_text, required=False, default="")


def choice_field(name: str, choices: tuple[str, ...], *, default: str | None = None) -> FieldSpec:
    if default is None:
        return FieldSpec(name, partial(require_choice, choices=choices))
    return FieldSpec(
        name,
        partial(require_choice, choices=choices),
        required=False,
        default=default,
    )


def int_field(name: str, *, minimum: int | None = None, default: int | None = None) -> FieldSpec:
    validator = partial(require_int, minimum=minimum) if minimum is not None else require_int
    if default is None:
        return FieldSpec(name, validator, cli_type=int)
    return FieldSpec(name, validator, required=False, default=default, cli_type=int)


def kg_field(name: str, *, default: int | None = None) -> FieldSpec:
    if default is None:
        return FieldSpec(name, require_kg, cli_type=int)
    return FieldSpec(name, require_kg, required=False, default=default, cli_type=int)


def cents_field(name: str, *, default: int = 0) -> FieldSpec:
    return FieldSpec(name, require_cents, required=False, default=default, cli_type=int)


def total_cents_field() -> FieldSpec:
    """The money total nearly every priced entity carries."""
    return cents_field("total_cents")


def bp_field(name: str, *, default: int = 0) -> FieldSpec:
    """Basis-point percentage field, 0..10000."""
    return FieldSpec(name, require_percent_bp, required=False, default=default, cli_type=int)


def date_field(name: str) -> FieldSpec:
    return FieldSpec(name, require_date)


def ref_field(name: str, entity: str) -> FieldSpec:
    """A required foreign-key field referencing another entity."""
    return FieldSpec(name, partial(require_int, minimum=1), reference=entity, cli_type=int)


def facility_ref() -> FieldSpec:
    """The facility an entity belongs to; nearly every entity has one."""
    return ref_field("facility_id", "facility")


def material_ref() -> FieldSpec:
    """The material stream an entity concerns."""
    return ref_field("material_id", "material")


def party_ref() -> FieldSpec:
    """The counterparty an entity concerns."""
    return ref_field("party_id", "party")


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


def optional_facility_ref() -> FieldSpec:
    """Optional facility link; omitted means plant-wide."""
    return optional_ref_field("facility_id", "facility")


def optional_material_ref() -> FieldSpec:
    """Optional material link; omitted means all streams."""
    return optional_ref_field("material_id", "material")


def optional_party_ref() -> FieldSpec:
    """Optional counterparty link; omitted means internal."""
    return optional_ref_field("party_id", "party")


def minute_of_day_field(name: str) -> FieldSpec:
    """Minutes since midnight, 0..1439; overnight ends wrap in logic."""
    return FieldSpec(
        name,
        partial(require_int, minimum=0, maximum=1439),
        cli_type=int,
    )


def status_field(choices: tuple[str, ...], default: str) -> FieldSpec:
    return FieldSpec(
        "status",
        partial(require_choice, choices=choices),
        required=False,
        default=default,
    )


RECORDED_TRANSITIONS: Transitions = {
    "recorded": ("verified", "void"),
    "verified": ("void",),
    "void": (),
}
"""Lifecycle shared by readings and samples: recorded, then verified
or voided; a verified record can still be voided, never edited back."""

ACTIVE_TRANSITIONS: Transitions = {
    "active": ("paused", "retired"),
    "paused": ("active", "retired"),
    "retired": (),
}
"""Lifecycle shared by configured entities that can pause and retire."""


def recorded_status_field() -> FieldSpec:
    """Status field for the recorded/verified/void lifecycle."""
    return status_field(("recorded", "verified", "void"), "recorded")
