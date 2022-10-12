"""Stock movement, line run and contract entity specs."""

from __future__ import annotations

from functools import partial

from sortmark.spec_helpers import ref_field as _ref
from sortmark.spec_helpers import status_field as _status
from sortmark.specs import EntitySpec, FieldSpec, SpecRegistry
from sortmark.validation import (
    optional_text,
    require_cents,
    require_choice,
    require_code,
    require_date,
    require_int,
    require_kg,
)

MOVEMENT_SPEC = EntitySpec(
    name="movement",
    table="stock_movements",
    fields=(
        FieldSpec("code", require_code),
        _ref("facility_id", "facility"),
        _ref("material_id", "material"),
        FieldSpec(
            "kind",
            partial(
                require_choice,
                choices=("inbound", "baled", "shipped", "residue", "adjustment"),
            ),
        ),
        FieldSpec("kg", require_int, cli_type=int),
        FieldSpec("moved_on", require_date),
        FieldSpec("note", optional_text, required=False, default=""),
    ),
    status_field=None,
)

RUN_SPEC = EntitySpec(
    name="run",
    table="line_runs",
    fields=(
        FieldSpec("code", require_code),
        _ref("line_id", "line"),
        FieldSpec("shift_date", require_date),
        FieldSpec("input_kg", require_kg, required=False, default=0, cli_type=int),
        FieldSpec("output_kg", require_kg, required=False, default=0, cli_type=int),
        FieldSpec("residue_kg", require_kg, required=False, default=0, cli_type=int),
        FieldSpec(
            "downtime_minutes",
            partial(require_int, minimum=0),
            required=False,
            default=0,
            cli_type=int,
        ),
        _status(("planned", "running", "complete", "cancelled"), "planned"),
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
        FieldSpec("code", require_code),
        _ref("party_id", "party"),
        _ref("material_id", "material"),
        FieldSpec("price_cents_per_tonne", require_cents, required=False, default=0, cli_type=int),
        FieldSpec("min_kg_per_month", require_kg, required=False, default=0, cli_type=int),
        FieldSpec("starts_on", require_date),
        FieldSpec("ends_on", require_date),
        _status(("draft", "active", "expired", "terminated"), "draft"),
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
