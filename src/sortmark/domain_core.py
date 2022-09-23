"""Core entity specs: facility, material, party, sorting line."""

from __future__ import annotations

from functools import partial

from sortmark.specs import EntitySpec, FieldSpec, SpecRegistry
from sortmark.validation import (
    optional_text,
    require_cents,
    require_choice,
    require_code,
    require_int,
    require_percent_bp,
    require_text,
)

MATERIAL_CATEGORIES = (
    "plastic",
    "paper",
    "cardboard",
    "glass",
    "metal",
    "organic",
    "textile",
    "mixed",
    "residue",
)

FACILITY_SPEC = EntitySpec(
    name="facility",
    table="facilities",
    fields=(
        FieldSpec("code", require_code),
        FieldSpec("name", require_text),
        FieldSpec("city", require_text),
        FieldSpec("permit_ref", optional_text, required=False, default=""),
        FieldSpec(
            "status",
            partial(require_choice, choices=("active", "suspended", "closed")),
            required=False,
            default="active",
        ),
    ),
    status_field="status",
    transitions={
        "active": ("suspended", "closed"),
        "suspended": ("active", "closed"),
        "closed": (),
    },
)

MATERIAL_SPEC = EntitySpec(
    name="material",
    table="materials",
    fields=(
        FieldSpec("code", require_code),
        FieldSpec("name", require_text),
        FieldSpec("category", partial(require_choice, choices=MATERIAL_CATEGORIES)),
        FieldSpec(
            "target_contamination_bp",
            require_percent_bp,
            required=False,
            default=500,
            cli_type=int,
        ),
        FieldSpec(
            "reject_contamination_bp",
            require_percent_bp,
            required=False,
            default=2500,
            cli_type=int,
        ),
        FieldSpec(
            "price_cents_per_tonne",
            require_cents,
            required=False,
            default=0,
            cli_type=int,
        ),
        FieldSpec(
            "status",
            partial(require_choice, choices=("active", "retired")),
            required=False,
            default="active",
        ),
    ),
    status_field="status",
    transitions={"active": ("retired",), "retired": ("active",)},
)

PARTY_SPEC = EntitySpec(
    name="party",
    table="parties",
    fields=(
        FieldSpec("code", require_code),
        FieldSpec("name", require_text),
        FieldSpec(
            "kind",
            partial(require_choice, choices=("supplier", "buyer", "haulier", "council")),
        ),
        FieldSpec("contact_email", optional_text, required=False, default=""),
        FieldSpec(
            "status",
            partial(require_choice, choices=("active", "suspended")),
            required=False,
            default="active",
        ),
    ),
    status_field="status",
    transitions={"active": ("suspended",), "suspended": ("active",)},
)

LINE_SPEC = EntitySpec(
    name="line",
    table="sorting_lines",
    fields=(
        FieldSpec("code", require_code),
        FieldSpec(
            "facility_id",
            partial(require_int, minimum=1),
            reference="facility",
            cli_type=int,
        ),
        FieldSpec("name", require_text),
        FieldSpec(
            "capacity_kg_per_hour",
            partial(require_int, minimum=1),
            cli_type=int,
        ),
        FieldSpec(
            "status",
            partial(require_choice, choices=("running", "maintenance", "stopped")),
            required=False,
            default="running",
        ),
    ),
    status_field="status",
    transitions={
        "running": ("maintenance", "stopped"),
        "maintenance": ("running", "stopped"),
        "stopped": ("running",),
    },
)


def register_core(registry: SpecRegistry) -> None:
    for spec in (FACILITY_SPEC, MATERIAL_SPEC, PARTY_SPEC, LINE_SPEC):
        registry.register(spec)
