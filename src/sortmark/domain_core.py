"""Core entity specs: facility, material, party, sorting line."""

from __future__ import annotations

from sortmark.spec_helpers import (
    bp_field,
    cents_field,
    choice_field,
    code_field,
    int_field,
    optional_text_field,
    ref_field,
    status_field,
    text_field,
)
from sortmark.specs import EntitySpec, SpecRegistry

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
        code_field(),
        text_field("name"),
        text_field("city"),
        optional_text_field("permit_ref"),
        status_field(("active", "suspended", "closed"), "active"),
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
        code_field(),
        text_field("name"),
        choice_field("category", MATERIAL_CATEGORIES),
        bp_field("target_contamination_bp", default=500),
        bp_field("reject_contamination_bp", default=2500),
        cents_field("price_cents_per_tonne"),
        status_field(("active", "retired"), "active"),
    ),
    status_field="status",
    transitions={"active": ("retired",), "retired": ("active",)},
)

PARTY_SPEC = EntitySpec(
    name="party",
    table="parties",
    fields=(
        code_field(),
        text_field("name"),
        choice_field("kind", ("supplier", "buyer", "haulier", "council")),
        optional_text_field("contact_email"),
        status_field(("active", "suspended"), "active"),
    ),
    status_field="status",
    transitions={"active": ("suspended",), "suspended": ("active",)},
)

LINE_SPEC = EntitySpec(
    name="line",
    table="sorting_lines",
    fields=(
        code_field(),
        ref_field("facility_id", "facility"),
        text_field("name"),
        int_field("capacity_kg_per_hour", minimum=1),
        status_field(("running", "maintenance", "stopped"), "running"),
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
