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
    RECORDED_TRANSITIONS,
    bp_field,
    cents_field,
    choice_field,
    code_field,
    date_field,
    facility_ref,
    int_field,
    kg_field,
    optional_ref_field,
    recorded_status_field,
    ref_field,
    status_field,
    text_field,
)
from sortmark.specs import EntitySpec, SpecRegistry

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

FURNACE_GRADES = (
    "flint",
    "green_container",
    "amber_container",
    "mixed_melt",
    "aggregate",
)
SORT_COLOURS = ("clear", "green", "amber")
RUN_STATUSES = ("completed", "void")

COLOUR_SORT_RUN_SPEC = EntitySpec(
    name="colour-sort-run",
    table="colour_sort_runs",
    fields=(
        code_field(),
        facility_ref(),
        ref_field("lot_id", "cullet-lot"),
        ref_field("bunker_id", "cullet-bunker"),
        date_field("run_on"),
        text_field("operator"),
        choice_field("target_colour", SORT_COLOURS, default="clear"),
        kg_field("input_kg", default=0),
        kg_field("accepted_kg", default=0),
        kg_field("reject_kg", default=0),
        kg_field("fines_kg", default=0),
        bp_field("purity_bp", default=0),
        status_field(RUN_STATUSES, "completed"),
    ),
    transitions={"completed": ("void",), "void": ()},
    order_by="run_on, id",
)

CULLET_CHECK_SPEC = EntitySpec(
    name="cullet-check",
    table="cullet_checks",
    fields=(
        code_field(),
        facility_ref(),
        optional_ref_field("lot_id", "cullet-lot"),
        optional_ref_field("bunker_id", "cullet-bunker"),
        date_field("checked_on"),
        text_field("checker"),
        choice_field("grade", FURNACE_GRADES, default="mixed_melt"),
        bp_field("ceramic_bp", default=0),
        bp_field("metal_bp", default=0),
        bp_field("organic_bp", default=0),
        bp_field("moisture_bp", default=0),
        recorded_status_field(),
    ),
    transitions=dict(RECORDED_TRANSITIONS),
    order_by="checked_on, id",
)

FEED_STATUSES = ("fed", "void")

FURNACE_FEED_SPEC = EntitySpec(
    name="furnace-feed-batch",
    table="furnace_feed_batches",
    fields=(
        code_field(),
        facility_ref(),
        ref_field("bunker_id", "cullet-bunker"),
        date_field("fed_on"),
        choice_field("grade", FURNACE_GRADES, default="mixed_melt"),
        kg_field("net_kg", default=0),
        bp_field("cullet_share_bp", default=10000),
        status_field(FEED_STATUSES, "fed"),
    ),
    transitions={"fed": ("void",), "void": ()},
    order_by="fed_on, id",
)

SHIPMENT_STATUSES = ("dispatched", "delivered", "void")

CULLET_SHIPMENT_SPEC = EntitySpec(
    name="cullet-shipment",
    table="cullet_shipments",
    fields=(
        code_field(),
        facility_ref(),
        ref_field("bunker_id", "cullet-bunker"),
        text_field("buyer"),
        choice_field("grade", FURNACE_GRADES, default="mixed_melt"),
        date_field("shipped_on"),
        kg_field("net_kg", default=0),
        cents_field("price_cents_per_tonne"),
        bp_field("contamination_bp", default=0),
        cents_field("gross_cents"),
        cents_field("deduction_cents"),
        cents_field("haul_cents"),
        cents_field("net_cents"),
        status_field(SHIPMENT_STATUSES, "dispatched"),
    ),
    transitions={
        "dispatched": ("delivered", "void"),
        "delivered": (),
        "void": (),
    },
    order_by="shipped_on, id",
)

TARGET_STATUSES = ("active", "met", "missed", "closed")

GLASS_TARGET_SPEC = EntitySpec(
    name="glass-target",
    table="glass_targets",
    fields=(
        code_field(),
        facility_ref(),
        date_field("period_start"),
        int_field("period_days", minimum=1, default=30),
        bp_field("target_bp", default=0),
        kg_field("inbound_kg", default=0),
        kg_field("recovered_kg", default=0),
        status_field(TARGET_STATUSES, "active"),
    ),
    transitions={
        "active": ("met", "missed", "closed"),
        "met": ("closed",),
        "missed": ("closed",),
        "closed": (),
    },
    order_by="period_start, id",
)

GLASS_SPECS = (
    CULLET_SOURCE_SPEC,
    CULLET_LOT_SPEC,
    CULLET_BUNKER_SPEC,
    COLOUR_SORT_RUN_SPEC,
    CULLET_CHECK_SPEC,
    FURNACE_FEED_SPEC,
    CULLET_SHIPMENT_SPEC,
    GLASS_TARGET_SPEC,
)


def register_glass(registry: SpecRegistry) -> None:
    for spec in GLASS_SPECS:
        registry.register(spec)
