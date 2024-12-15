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
    bp_field,
    cents_field,
    choice_field,
    code_field,
    date_field,
    facility_ref,
    int_field,
    kg_field,
    optional_party_ref,
    ref_field,
    status_field,
    text_field,
)
from sortmark.specs import EntitySpec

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
