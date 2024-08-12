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
    cents_field,
    choice_field,
    code_field,
    date_field,
    facility_ref,
    int_field,
    kg_field,
    optional_party_ref,
    optional_ref_field,
    party_ref,
    recorded_status_field,
    ref_field,
    status_field,
    text_field,
)
from sortmark.specs import EntitySpec, SpecRegistry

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

PATHOGEN_RESULTS = ("pass", "fail", "pending")

COMPOST_QUALITY_SPEC = EntitySpec(
    name="compost-quality-test",
    table="compost_quality_tests",
    fields=(
        code_field(),
        ref_field("windrow_id", "windrow"),
        date_field("tested_on"),
        text_field("tester"),
        bp_field("moisture_bp"),
        bp_field("organic_matter_bp"),
        bp_field("germination_bp"),
        int_field("stability_index", minimum=0, default=0),
        choice_field("pathogen_result", PATHOGEN_RESULTS, default="pending"),
        recorded_status_field(),
    ),
    transitions=dict(RECORDED_TRANSITIONS),
    order_by="tested_on, id",
)

DIGESTATE_TANK_STATUSES = ("in_service", "cleaning", "repair", "retired")

DIGESTATE_TANK_SPEC = EntitySpec(
    name="digestate-tank",
    table="digestate_tanks",
    fields=(
        code_field(),
        facility_ref(),
        text_field("label"),
        int_field("capacity_litres", minimum=1, default=50000),
        int_field("current_litres", minimum=0, default=0),
        bp_field("solids_bp"),
        date_field("emptied_on"),
        status_field(DIGESTATE_TANK_STATUSES, "in_service"),
    ),
    transitions={
        "in_service": ("cleaning", "repair", "retired"),
        "cleaning": ("in_service", "repair", "retired"),
        "repair": ("in_service", "retired"),
        "retired": (),
    },
    order_by="label, id",
)

BIOGAS_READING_SPEC = EntitySpec(
    name="biogas-reading",
    table="biogas_readings",
    fields=(
        code_field(),
        facility_ref(),
        optional_ref_field("digestate_tank_id", "digestate-tank"),
        date_field("read_on"),
        text_field("reader"),
        bp_field("methane_bp"),
        bp_field("co2_bp"),
        int_field("flow_m3", minimum=0, default=0),
        int_field("pressure_mbar", minimum=0, default=0),
        recorded_status_field(),
    ),
    transitions=dict(RECORDED_TRANSITIONS),
    order_by="read_on, id",
)

COMPOST_GRADES = ("premium", "standard", "soil_conditioner", "mulch")
DISPATCH_STATUSES = ("planned", "loaded", "dispatched", "delivered", "cancelled")

COMPOST_DISPATCH_SPEC = EntitySpec(
    name="compost-dispatch",
    table="compost_dispatches",
    fields=(
        code_field(),
        facility_ref(),
        party_ref(),
        optional_ref_field("windrow_id", "windrow"),
        date_field("dispatched_on"),
        kg_field("kg", default=0),
        choice_field("grade", COMPOST_GRADES, default="standard"),
        int_field("price_cents_per_tonne", minimum=0, default=0),
        cents_field("total_cents"),
        status_field(DISPATCH_STATUSES, "planned"),
    ),
    transitions={
        "planned": ("loaded", "cancelled"),
        "loaded": ("dispatched", "cancelled"),
        "dispatched": ("delivered",),
        "delivered": (),
        "cancelled": (),
    },
    order_by="dispatched_on, id",
)

ORGANICS_SPECS = (
    FEEDSTOCK_BATCH_SPEC,
    WINDROW_SPEC,
    WINDROW_TURNING_SPEC,
    COMPOST_SCREENING_SPEC,
    COMPOST_QUALITY_SPEC,
    DIGESTATE_TANK_SPEC,
    BIOGAS_READING_SPEC,
    COMPOST_DISPATCH_SPEC,
)


def register_organics(registry: SpecRegistry) -> None:
    for spec in ORGANICS_SPECS:
        registry.register(spec)
