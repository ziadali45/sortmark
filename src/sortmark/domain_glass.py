"""Glass cullet entity specs: sources, lots, bunkers, targets.

Recovered glass only earns furnace prices when its colour is
known and its contamination is measured. Sources declare the
colour they mostly deliver and the contamination the plant will
tolerate from them; lots carry an exact colour mix in basis
points; bunkers hold one colour at a time so a clear batch is
never diluted by a green one. Weights are integer kilograms,
money integer cents and shares integer basis points throughout.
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
    ref_field,
    status_field,
    text_field,
)
from sortmark.specs import EntitySpec

CULLET_COLOURS = ("clear", "green", "amber", "mixed")
SOURCE_KINDS = (
    "kerbside",
    "bottle_bank",
    "commercial",
    "deposit_return",
    "internal_reject",
    "mixed",
)
SOURCE_STATUSES = ("active", "paused", "retired")

CULLET_SOURCE_SPEC = EntitySpec(
    name="cullet-source",
    table="cullet_sources",
    fields=(
        code_field(),
        facility_ref(),
        text_field("label"),
        choice_field("kind", SOURCE_KINDS, default="kerbside"),
        choice_field("colour", CULLET_COLOURS, default="mixed"),
        kg_field("expected_kg_per_day", default=0),
        bp_field("contamination_limit_bp", default=500),
        cents_field("purchase_cents_per_tonne"),
        status_field(SOURCE_STATUSES, "active"),
    ),
    transitions={
        "active": ("paused", "retired"),
        "paused": ("active", "retired"),
        "retired": (),
    },
    order_by="label, id",
)

LOT_STATUSES = ("received", "accepted", "rejected", "processed", "void")

CULLET_LOT_SPEC = EntitySpec(
    name="cullet-lot",
    table="cullet_lots",
    fields=(
        code_field(),
        facility_ref(),
        ref_field("source_id", "cullet-source"),
        date_field("received_on"),
        kg_field("net_kg", default=0),
        kg_field("processed_kg", default=0),
        bp_field("clear_bp", default=0),
        bp_field("green_bp", default=0),
        bp_field("amber_bp", default=0),
        bp_field("other_bp", default=0),
        bp_field("contamination_bp", default=0),
        bp_field("moisture_bp", default=0),
        status_field(LOT_STATUSES, "received"),
    ),
    transitions={
        "received": ("accepted", "rejected", "void"),
        "accepted": ("rejected", "processed", "void"),
        "rejected": ("void",),
        "processed": (),
        "void": (),
    },
    order_by="received_on, id",
)

BUNKER_STATUSES = ("open", "sealed", "closed")

CULLET_BUNKER_SPEC = EntitySpec(
    name="cullet-bunker",
    table="cullet_bunkers",
    fields=(
        code_field(),
        facility_ref(),
        text_field("label"),
        choice_field("colour", CULLET_COLOURS, default="mixed"),
        kg_field("capacity_kg", default=200000),
        kg_field("stock_kg", default=0),
        status_field(BUNKER_STATUSES, "open"),
    ),
    transitions={
        "open": ("sealed", "closed"),
        "sealed": ("open", "closed"),
        "closed": (),
    },
    order_by="label, id",
)
