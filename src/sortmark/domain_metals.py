"""Scrap metals entity specs: sources, lots, separation, trading.

The metals line buys scrap from contracted sources as lots,
splits each lot ferrous from non-ferrous over a magnet and an
eddy-current separator, shears oversize pieces to grade length,
bales the recovered metal for sale at a cents-per-kilogram
price, and tracks recovery against period targets. Moisture,
contamination and ferrous shares are integer basis points;
money is integer cents per kilogram.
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
    optional_party_ref,
    optional_ref_field,
    recorded_status_field,
    ref_field,
    status_field,
    text_field,
)
from sortmark.specs import EntitySpec, SpecRegistry

METAL_TYPES = (
    "steel",
    "cast_iron",
    "aluminium",
    "copper",
    "brass",
    "stainless",
    "zinc",
    "lead",
    "mixed",
)
SOURCE_KINDS = (
    "demolition",
    "manufacturing",
    "municipal",
    "automotive",
    "appliance",
    "mixed",
)
SOURCE_STATUSES = ("active", "suspended", "retired")

METAL_SOURCE_SPEC = EntitySpec(
    name="metal-source",
    table="metal_sources",
    fields=(
        code_field(),
        facility_ref(),
        optional_party_ref(),
        text_field("label"),
        choice_field("kind", SOURCE_KINDS, default="mixed"),
        kg_field("contracted_kg_per_month", default=0),
        bp_field("expected_ferrous_bp"),
        status_field(SOURCE_STATUSES, "active"),
    ),
    transitions={
        "active": ("suspended", "retired"),
        "suspended": ("active", "retired"),
        "retired": (),
    },
    order_by="label, id",
)

LOT_STATUSES = (
    "received",
    "accepted",
    "quarantined",
    "rejected",
    "separated",
    "processed",
)

METAL_LOT_SPEC = EntitySpec(
    name="metal-lot",
    table="metal_lots",
    fields=(
        code_field(),
        facility_ref(),
        ref_field("metal_source_id", "metal-source"),
        optional_party_ref(),
        text_field("label"),
        choice_field("metal_type", METAL_TYPES, default="mixed"),
        date_field("received_on"),
        kg_field("gross_kg", default=0),
        bp_field("moisture_bp"),
        bp_field("contamination_bp"),
        bp_field("ferrous_bp"),
        int_field("price_cents_per_kg", minimum=0, default=0),
        cents_field("total_cents"),
        status_field(LOT_STATUSES, "received"),
    ),
    transitions={
        "received": ("accepted", "quarantined", "rejected"),
        "accepted": ("quarantined", "separated", "processed"),
        "quarantined": ("accepted", "rejected"),
        "rejected": (),
        "separated": ("processed",),
        "processed": (),
    },
    order_by="received_on, id",
)

METAL_GRADES = (
    "heavy_melt",
    "shredded",
    "busheling",
    "ubc",
    "extrusion",
    "wire",
    "mixed",
)
GRADE_STATUSES = ("draft", "active", "retired")

METAL_GRADE_SPEC = EntitySpec(
    name="metal-grade",
    table="metal_grades",
    fields=(
        code_field(),
        facility_ref(),
        text_field("label"),
        choice_field("metal_type", METAL_TYPES, default="mixed"),
        choice_field("grade", METAL_GRADES, default="mixed"),
        int_field("price_cents_per_kg", minimum=0, default=0),
        bp_field("max_contamination_bp"),
        bp_field("max_moisture_bp"),
        status_field(GRADE_STATUSES, "draft"),
    ),
    transitions={
        "draft": ("active", "retired"),
        "active": ("retired",),
        "retired": (),
    },
    order_by="label, id",
)

MAGNET_RUN_SPEC = EntitySpec(
    name="magnet-separation-run",
    table="magnet_separation_runs",
    fields=(
        code_field(),
        ref_field("metal_lot_id", "metal-lot"),
        date_field("run_on"),
        text_field("operator"),
        kg_field("input_kg", default=0),
        kg_field("ferrous_kg", default=0),
        kg_field("nonferrous_kg", default=0),
        kg_field("reject_kg", default=0),
        int_field("magnet_strength_mt", minimum=0, default=0),
        recorded_status_field(),
    ),
    transitions=dict(RECORDED_TRANSITIONS),
    order_by="run_on, id",
)

EDDY_RUN_SPEC = EntitySpec(
    name="eddy-current-run",
    table="eddy_current_runs",
    fields=(
        code_field(),
        ref_field("metal_lot_id", "metal-lot"),
        date_field("run_on"),
        text_field("operator"),
        kg_field("input_kg", default=0),
        kg_field("recovered_kg", default=0),
        kg_field("residue_kg", default=0),
        kg_field("reject_kg", default=0),
        int_field("rotor_hz", minimum=0, default=0),
        recorded_status_field(),
    ),
    transitions=dict(RECORDED_TRANSITIONS),
    order_by="run_on, id",
)

SHEAR_STATUSES = ("planned", "in_progress", "completed", "cancelled")

SHEAR_ORDER_SPEC = EntitySpec(
    name="shear-order",
    table="shear_orders",
    fields=(
        code_field(),
        facility_ref(),
        optional_ref_field("metal_lot_id", "metal-lot"),
        optional_ref_field("metal_grade_id", "metal-grade"),
        text_field("label"),
        date_field("ordered_on"),
        date_field("due_on"),
        kg_field("input_kg", default=0),
        kg_field("output_kg", default=0),
        kg_field("scrap_kg", default=0),
        int_field("target_length_mm", minimum=0, default=0),
        status_field(SHEAR_STATUSES, "planned"),
    ),
    transitions={
        "planned": ("in_progress", "completed", "cancelled"),
        "in_progress": ("completed", "cancelled"),
        "completed": (),
        "cancelled": (),
    },
    order_by="due_on, id",
)

BALE_STATUSES = ("stored", "reserved", "shipped", "rejected")

METAL_BALE_SPEC = EntitySpec(
    name="metal-bale",
    table="metal_bales",
    fields=(
        code_field(),
        facility_ref(),
        optional_ref_field("metal_lot_id", "metal-lot"),
        optional_ref_field("metal_grade_id", "metal-grade"),
        optional_party_ref(),
        text_field("label"),
        choice_field("metal_type", METAL_TYPES, default="mixed"),
        date_field("baled_on"),
        kg_field("kg", default=0),
        int_field("length_mm", minimum=0, default=0),
        int_field("width_mm", minimum=0, default=0),
        int_field("height_mm", minimum=0, default=0),
        int_field("density_kg_per_m3", minimum=0, default=0),
        int_field("price_cents_per_kg", minimum=0, default=0),
        cents_field("total_cents"),
        status_field(BALE_STATUSES, "stored"),
    ),
    transitions={
        "stored": ("reserved", "rejected"),
        "reserved": ("shipped", "stored"),
        "shipped": (),
        "rejected": (),
    },
    order_by="baled_on, id",
)

TARGET_STATUSES = ("open", "met", "missed", "cancelled")

METAL_TARGET_SPEC = EntitySpec(
    name="metal-target",
    table="metal_targets",
    fields=(
        code_field(),
        facility_ref(),
        text_field("label"),
        choice_field("metal_type", METAL_TYPES, default="mixed"),
        date_field("period_start"),
        date_field("period_end"),
        kg_field("target_kg", default=0),
        kg_field("actual_kg", default=0),
        bp_field("target_recovery_bp"),
        status_field(TARGET_STATUSES, "open"),
    ),
    transitions={
        "open": ("met", "missed", "cancelled"),
        "met": (),
        "missed": (),
        "cancelled": (),
    },
    order_by="period_end, id",
)

METALS_SPECS = (
    METAL_SOURCE_SPEC,
    METAL_LOT_SPEC,
    MAGNET_RUN_SPEC,
    EDDY_RUN_SPEC,
    METAL_GRADE_SPEC,
    SHEAR_ORDER_SPEC,
    METAL_BALE_SPEC,
    METAL_TARGET_SPEC,
)


def register_metals(registry: SpecRegistry) -> None:
    for spec in METALS_SPECS:
        registry.register(spec)
