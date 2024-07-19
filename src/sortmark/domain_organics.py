"""Organics entity specs: feedstock, windrows, compost, biogas.

The organics line takes food and green waste in as feedstock
batches, builds them into windrows that are turned while they
heat, screens the mature compost, tests it before dispatch,
and stores digestate beside the biogas readings that show how
the anaerobic side is performing. Moisture, carbon, nitrogen
and gas shares are integer basis points; temperatures are
tenths of a degree; money is integer cents per tonne.
"""

from __future__ import annotations

from sortmark.spec_helpers import (
    RECORDED_TRANSITIONS,
    bp_field,
    choice_field,
    code_field,
    date_field,
    facility_ref,
    int_field,
    kg_field,
    optional_party_ref,
    recorded_status_field,
    ref_field,
    status_field,
    text_field,
)
from sortmark.specs import EntitySpec

FEEDSTOCK_KINDS = ("food_waste", "green_waste", "manure", "woodchip", "sludge", "mixed")
FEEDSTOCK_STATUSES = ("received", "accepted", "quarantined", "rejected", "consumed")

FEEDSTOCK_BATCH_SPEC = EntitySpec(
    name="feedstock-batch",
    table="feedstock_batches",
    fields=(
        code_field(),
        facility_ref(),
        optional_party_ref(),
        text_field("label"),
        choice_field("kind", FEEDSTOCK_KINDS, default="mixed"),
        date_field("received_on"),
        kg_field("wet_kg", default=0),
        bp_field("moisture_bp"),
        bp_field("carbon_bp"),
        bp_field("nitrogen_bp"),
        bp_field("contamination_bp"),
        status_field(FEEDSTOCK_STATUSES, "received"),
    ),
    transitions={
        "received": ("accepted", "quarantined", "rejected"),
        "accepted": ("quarantined", "consumed"),
        "quarantined": ("accepted", "rejected"),
        "rejected": (),
        "consumed": (),
    },
    order_by="received_on, id",
)

WINDROW_STATUSES = ("forming", "active", "curing", "mature", "screened", "closed")

WINDROW_SPEC = EntitySpec(
    name="windrow",
    table="windrows",
    fields=(
        code_field(),
        facility_ref(),
        text_field("label"),
        date_field("formed_on"),
        kg_field("initial_kg", default=0),
        kg_field("current_kg", default=0),
        int_field("length_m", minimum=0, default=0),
        status_field(WINDROW_STATUSES, "forming"),
    ),
    transitions={
        "forming": ("active", "closed"),
        "active": ("curing", "closed"),
        "curing": ("mature", "active", "closed"),
        "mature": ("screened", "curing", "closed"),
        "screened": ("closed",),
        "closed": (),
    },
    order_by="formed_on, id",
)

WINDROW_TURNING_SPEC = EntitySpec(
    name="windrow-turning",
    table="windrow_turnings",
    fields=(
        code_field(),
        ref_field("windrow_id", "windrow"),
        date_field("turned_on"),
        text_field("operator"),
        int_field("temp_before_c_x10", minimum=0, default=0),
        int_field("temp_after_c_x10", minimum=0, default=0),
        bp_field("moisture_bp"),
        int_field("water_added_litres", minimum=0, default=0),
        recorded_status_field(),
    ),
    transitions=dict(RECORDED_TRANSITIONS),
    order_by="turned_on, id",
)

COMPOST_SCREENING_SPEC = EntitySpec(
    name="compost-screening",
    table="compost_screenings",
    fields=(
        code_field(),
        ref_field("windrow_id", "windrow"),
        date_field("screened_on"),
        text_field("operator"),
        kg_field("input_kg", default=0),
        kg_field("fine_kg", default=0),
        kg_field("oversize_kg", default=0),
        kg_field("reject_kg", default=0),
        int_field("screen_mm", minimum=1, default=10),
        recorded_status_field(),
    ),
    transitions=dict(RECORDED_TRANSITIONS),
    order_by="screened_on, id",
)
