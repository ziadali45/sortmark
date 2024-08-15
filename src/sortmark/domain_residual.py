"""Residual disposal entity specs: streams, contractors, cells.

What sorting cannot sell leaves as residual: fines, rejects and
mixed residue. Each stream declares how much contamination its
disposal route tolerates and what share could still be diverted.
Contractors carry the gate fee, haul rate and landfill tax they
charge per tonne; landfill cells track filled weight against
permitted capacity. Weights are integer kilograms, money integer
cents and shares integer basis points throughout.
"""

from __future__ import annotations

from sortmark.spec_helpers import (
    bp_field,
    cents_field,
    choice_field,
    code_field,
    date_field,
    facility_ref,
    kg_field,
    optional_ref_field,
    status_field,
    text_field,
)
from sortmark.specs import EntitySpec

STREAM_KINDS = (
    "fines",
    "rejects",
    "glass_fines",
    "organics_residue",
    "mixed_residual",
    "hazardous",
)
STREAM_STATUSES = ("active", "paused", "retired")

RESIDUAL_STREAM_SPEC = EntitySpec(
    name="residual-stream",
    table="residual_streams",
    fields=(
        code_field(),
        facility_ref(),
        text_field("label"),
        choice_field("kind", STREAM_KINDS, default="mixed_residual"),
        kg_field("expected_kg_per_day", default=0),
        bp_field("contamination_limit_bp", default=1000),
        bp_field("divertible_bp", default=0),
        status_field(STREAM_STATUSES, "active"),
    ),
    transitions={
        "active": ("paused", "retired"),
        "paused": ("active", "retired"),
        "retired": (),
    },
    order_by="label, id",
)

CONTRACTOR_STATUSES = ("active", "suspended", "retired")

DISPOSAL_CONTRACTOR_SPEC = EntitySpec(
    name="disposal-contractor",
    table="disposal_contractors",
    fields=(
        code_field(),
        facility_ref(),
        text_field("label"),
        text_field("permit_no"),
        cents_field("gate_fee_cents_per_tonne"),
        cents_field("haul_cents_per_tonne"),
        cents_field("tax_cents_per_tonne"),
        status_field(CONTRACTOR_STATUSES, "active"),
    ),
    transitions={
        "active": ("suspended", "retired"),
        "suspended": ("active", "retired"),
        "retired": (),
    },
    order_by="label, id",
)

CELL_STATUSES = ("open", "filling", "capping", "closed")

LANDFILL_CELL_SPEC = EntitySpec(
    name="landfill-cell",
    table="landfill_cells",
    fields=(
        code_field(),
        facility_ref(),
        optional_ref_field("contractor_id", "disposal-contractor"),
        text_field("label"),
        kg_field("capacity_kg", default=1000000),
        kg_field("filled_kg", default=0),
        date_field("opened_on"),
        status_field(CELL_STATUSES, "open"),
    ),
    transitions={
        "open": ("filling", "capping", "closed"),
        "filling": ("capping", "closed"),
        "capping": ("closed",),
        "closed": (),
    },
    order_by="label, id",
)
