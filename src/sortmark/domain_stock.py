"""Stock movement, line run and contract entity specs."""

from __future__ import annotations

from sortmark.spec_helpers import (
    cents_field,
    choice_field,
    code_field,
    date_field,
    int_field,
    kg_field,
    optional_text_field,
    ref_field,
    status_field,
)
from sortmark.specs import EntitySpec, SpecRegistry

MOVEMENT_SPEC = EntitySpec(
    name="movement",
    table="stock_movements",
    fields=(
        code_field(),
        ref_field("facility_id", "facility"),
        ref_field("material_id", "material"),
        choice_field("kind", ("inbound", "baled", "shipped", "residue", "adjustment")),
        int_field("kg"),
        date_field("moved_on"),
        optional_text_field("note"),
    ),
    status_field=None,
)

RUN_SPEC = EntitySpec(
    name="run",
    table="line_runs",
    fields=(
        code_field(),
        ref_field("line_id", "line"),
        date_field("shift_date"),
        kg_field("input_kg", default=0),
        kg_field("output_kg", default=0),
        kg_field("residue_kg", default=0),
        int_field("downtime_minutes", minimum=0, default=0),
        status_field(("planned", "running", "complete", "cancelled"), "planned"),
    ),
    status_field="status",
    transitions={
        "planned": ("running", "cancelled"),
        "running": ("complete", "cancelled"),
        "complete": (),
        "cancelled": (),
    },
)

CONTRACT_SPEC = EntitySpec(
    name="contract",
    table="contracts",
    fields=(
        code_field(),
        ref_field("party_id", "party"),
        ref_field("material_id", "material"),
        cents_field("price_cents_per_tonne"),
        kg_field("min_kg_per_month", default=0),
        date_field("starts_on"),
        date_field("ends_on"),
        status_field(("draft", "active", "expired", "terminated"), "draft"),
    ),
    status_field="status",
    transitions={
        "draft": ("active", "terminated"),
        "active": ("expired", "terminated"),
        "expired": (),
        "terminated": (),
    },
)


def register_stock(registry: SpecRegistry) -> None:
    for spec in (MOVEMENT_SPEC, RUN_SPEC, CONTRACT_SPEC):
        registry.register(spec)
