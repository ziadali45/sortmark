"""Timber entity specs: sources, lots, chip and mulch lots.

Recovered wood is bought and sold on dry fibre, not on the
water it happens to carry, so every weight here is integer
grams and every moisture, contamination, paint and treatment
share is integer basis points. A source declares the grade
band it tolerates, the moisture the plant targets and the
prices a dry-corrected tonne earns as chip, mulch and energy;
lots are judged against their source at the gate and chip and
mulch lots carry the stock shipments draw down.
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

SOURCE_KINDS = (
    "construction",
    "demolition",
    "forestry",
    "sawmill",
    "pallet",
    "landscaping",
)
GRADE_BANDS = ("clean", "painted", "treated")
SOURCE_STATUSES = ("active", "paused", "retired")

TIMBER_SOURCE_SPEC = EntitySpec(
    name="timber-source",
    table="timber_sources",
    fields=(
        code_field(),
        facility_ref(),
        text_field("label"),
        choice_field("source_kind", SOURCE_KINDS, default="construction"),
        choice_field("max_grade_band", GRADE_BANDS, default="painted"),
        bp_field("moisture_limit_bp", default=3500),
        bp_field("target_moisture_bp", default=2000),
        bp_field("contamination_limit_bp", default=500),
        cents_field("base_price_cents_per_tonne"),
        cents_field("mulch_price_cents_per_tonne"),
        cents_field("energy_cents_per_gj"),
        status_field(SOURCE_STATUSES, "active"),
    ),
    transitions={
        "active": ("paused", "retired"),
        "paused": ("active", "retired"),
        "retired": (),
    },
    order_by="label, id",
)

LOT_STATUSES = ("received", "accepted", "rejected", "chipped", "void")

TIMBER_LOT_SPEC = EntitySpec(
    name="timber-lot",
    table="timber_lots",
    fields=(
        code_field(),
        facility_ref(),
        ref_field("source_id", "timber-source"),
        text_field("supplier"),
        date_field("received_on"),
        kg_field("gross_g", default=0),
        kg_field("tare_g", default=0),
        kg_field("net_g", default=0),
        kg_field("dry_g", default=0),
        bp_field("moisture_bp", default=0),
        bp_field("contamination_bp", default=0),
        bp_field("paint_bp", default=0),
        bp_field("treatment_bp", default=0),
        choice_field("grade_band", GRADE_BANDS, default="clean"),
        status_field(LOT_STATUSES, "received"),
    ),
    transitions={
        "received": ("accepted", "rejected", "void"),
        "accepted": ("rejected", "chipped", "void"),
        "rejected": ("void",),
        "chipped": ("accepted",),
        "void": (),
    },
    order_by="received_on, id",
)

CHIP_BATCH_STATUSES = ("chipping", "completed", "void")

CHIP_BATCH_SPEC = EntitySpec(
    name="chip-batch",
    table="chip_batches",
    fields=(
        code_field(),
        facility_ref(),
        ref_field("lot_id", "timber-lot"),
        date_field("chipped_on"),
        text_field("operator"),
        kg_field("input_g", default=0),
        kg_field("input_dry_g", default=0),
        int_field("screen_mm", minimum=0, default=0),
        status_field(CHIP_BATCH_STATUSES, "chipping"),
    ),
    transitions={"chipping": ("completed", "void"), "completed": (), "void": ()},
    order_by="chipped_on, id",
)

STOCK_LOT_STATUSES = ("available", "sealed", "depleted", "closed")
STOCK_LOT_TRANSITIONS = {
    "available": ("sealed", "depleted", "closed"),
    "sealed": ("available", "closed"),
    "depleted": ("available", "closed"),
    "closed": (),
}

CHIP_LOT_SPEC = EntitySpec(
    name="chip-lot",
    table="chip_lots",
    fields=(
        code_field(),
        facility_ref(),
        ref_field("source_id", "timber-source"),
        optional_ref_field("chip_batch_id", "chip-batch"),
        date_field("produced_on"),
        kg_field("capacity_g", default=500000000),
        kg_field("net_g", default=0),
        kg_field("dry_g", default=0),
        kg_field("stock_g", default=0),
        bp_field("moisture_bp", default=0),
        bp_field("ash_bp", default=0),
        status_field(STOCK_LOT_STATUSES, "available"),
    ),
    transitions=dict(STOCK_LOT_TRANSITIONS),
    order_by="produced_on, id",
)
