"""Warehouse entity specs: bays, stockpiles, counts, quarantine.

Sorted material waits in storage bays and outdoor stockpiles
before dispatch. A bay carries a capacity and an exact current
balance moved only by bay movements and count reconciliation; a
stockpile's weight is estimated from surveyed volume and bulk
density, with each survey storing its variance against the last
estimate. Inventory counts compare book kilograms with counted
kilograms per bay and value the variance. Quarantine holds keep
suspect material out of dispatch until released or disposed, and
loading slots book bay capacity against a party and a time.
Weights are integer kilograms throughout.
"""

from __future__ import annotations

from sortmark.spec_helpers import (
    cents_field,
    choice_field,
    code_field,
    date_field,
    facility_ref,
    int_field,
    kg_field,
    material_ref,
    minute_of_day_field,
    optional_material_ref,
    optional_ref_field,
    optional_text_field,
    party_ref,
    recorded_status_field,
    ref_field,
    status_field,
    text_field,
)
from sortmark.specs import EntitySpec, SpecRegistry

BAY_STATUSES = ("active", "full", "maintenance", "closed")

STORAGE_BAY_SPEC = EntitySpec(
    name="storage-bay",
    table="storage_bays",
    fields=(
        code_field(),
        facility_ref(),
        optional_material_ref(),
        text_field("label"),
        kg_field("capacity_kg"),
        kg_field("current_kg", default=0),
        status_field(BAY_STATUSES, "active"),
    ),
    transitions={
        "active": ("full", "maintenance", "closed"),
        "full": ("active", "maintenance", "closed"),
        "maintenance": ("active", "closed"),
        "closed": ("active",),
    },
    order_by="label, id",
)

STOCKPILE_STATUSES = ("building", "ready", "loading", "depleted", "closed")

STOCKPILE_SPEC = EntitySpec(
    name="stockpile",
    table="stockpiles",
    fields=(
        code_field(),
        ref_field("bay_id", "storage-bay"),
        material_ref(),
        date_field("formed_on"),
        int_field("volume_m3_x10", minimum=0, default=0),
        int_field("density_kg_per_m3", minimum=1, default=500),
        kg_field("estimated_kg", default=0),
        status_field(STOCKPILE_STATUSES, "building"),
    ),
    transitions={
        "building": ("ready", "closed"),
        "ready": ("loading", "building", "closed"),
        "loading": ("ready", "depleted", "closed"),
        "depleted": ("building", "closed"),
        "closed": (),
    },
    order_by="formed_on, id",
)

STOCKPILE_SURVEY_SPEC = EntitySpec(
    name="stockpile-survey",
    table="stockpile_surveys",
    fields=(
        code_field(),
        ref_field("stockpile_id", "stockpile"),
        date_field("surveyed_on"),
        text_field("surveyor"),
        int_field("volume_m3_x10", minimum=0, default=0),
        int_field("density_kg_per_m3", minimum=1, default=500),
        kg_field("estimated_kg", default=0),
        int_field("variance_kg", default=0),
        recorded_status_field(),
    ),
    transitions={
        "recorded": ("verified", "void"),
        "verified": ("void",),
        "void": (),
    },
    order_by="surveyed_on, id",
)

COUNT_STATUSES = ("planned", "counting", "reconciled", "closed", "cancelled")

INVENTORY_COUNT_SPEC = EntitySpec(
    name="inventory-count",
    table="inventory_counts",
    fields=(
        code_field(),
        facility_ref(),
        date_field("counted_on"),
        text_field("counter"),
        kg_field("book_kg", default=0),
        kg_field("counted_kg", default=0),
        int_field("variance_kg", default=0),
        int_field("variance_cents", default=0),
        status_field(COUNT_STATUSES, "planned"),
    ),
    transitions={
        "planned": ("counting", "cancelled"),
        "counting": ("reconciled", "cancelled"),
        "reconciled": ("closed",),
        "closed": (),
        "cancelled": (),
    },
    order_by="counted_on, id",
)


COUNT_LINE_SPEC = EntitySpec(
    name="count-line",
    table="count_lines",
    fields=(
        code_field(),
        ref_field("count_id", "inventory-count"),
        ref_field("bay_id", "storage-bay"),
        kg_field("book_kg", default=0),
        kg_field("counted_kg", default=0),
        int_field("variance_kg", default=0),
        cents_field("unit_value_cents_per_tonne"),
        int_field("variance_cents", default=0),
    ),
    status_field=None,
    order_by="count_id, id",
)

HOLD_REASONS = ("contamination", "moisture", "damage", "suspect_load", "other")
HOLD_STATUSES = ("held", "released", "disposed")

QUARANTINE_HOLD_SPEC = EntitySpec(
    name="quarantine-hold",
    table="quarantine_holds",
    fields=(
        code_field(),
        facility_ref(),
        optional_ref_field("bay_id", "storage-bay"),
        optional_material_ref(),
        choice_field("reason", HOLD_REASONS, default="contamination"),
        date_field("held_on"),
        optional_text_field("released_on"),
        kg_field("quantity_kg", default=0),
        text_field("held_by"),
        status_field(HOLD_STATUSES, "held"),
    ),
    transitions={
        "held": ("released", "disposed"),
        "released": (),
        "disposed": (),
    },
    order_by="held_on, id",
)

BAY_MOVEMENT_SPEC = EntitySpec(
    name="bay-movement",
    table="bay_movements",
    fields=(
        code_field(),
        optional_ref_field("from_bay_id", "storage-bay"),
        optional_ref_field("to_bay_id", "storage-bay"),
        material_ref(),
        date_field("moved_on"),
        kg_field("quantity_kg"),
        text_field("moved_by"),
        recorded_status_field(),
    ),
    transitions={
        "recorded": ("verified", "void"),
        "verified": ("void",),
        "void": (),
    },
    order_by="moved_on, id",
)

SLOT_STATUSES = ("open", "booked", "loading", "completed", "cancelled")

LOADING_SLOT_SPEC = EntitySpec(
    name="loading-slot",
    table="loading_slots",
    fields=(
        code_field(),
        ref_field("bay_id", "storage-bay"),
        party_ref(),
        date_field("slot_on"),
        minute_of_day_field("start_minute"),
        int_field("duration_minutes", minimum=1, default=60),
        kg_field("capacity_kg"),
        kg_field("booked_kg", default=0),
        status_field(SLOT_STATUSES, "open"),
    ),
    transitions={
        "open": ("booked", "cancelled"),
        "booked": ("loading", "cancelled"),
        "loading": ("completed",),
        "completed": (),
        "cancelled": (),
    },
    order_by="slot_on, start_minute, id",
)

WAREHOUSE_SPECS = (
    STORAGE_BAY_SPEC,
    STOCKPILE_SPEC,
    STOCKPILE_SURVEY_SPEC,
    INVENTORY_COUNT_SPEC,
    COUNT_LINE_SPEC,
    QUARANTINE_HOLD_SPEC,
    BAY_MOVEMENT_SPEC,
    LOADING_SLOT_SPEC,
)


def register_warehouse(registry: SpecRegistry) -> None:
    for spec in WAREHOUSE_SPECS:
        registry.register(spec)
