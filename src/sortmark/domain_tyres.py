"""Tyre and rubber recycling entity specs.

End-of-life tyres arrive from a source, are graded by wear,
shredded into crumb rubber, steel wire and textile fluff,
and shipped as recovered product against a recovery target.
A tyre source carries the wear limit, the crumb purity floor
and the lot, crumb, steel and fluff prices that grade and
value each stage. Grams, cents and basis points are integers
throughout; prices are cents per kilogram.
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
    optional_party_ref,
    optional_ref_field,
    recorded_status_field,
    ref_field,
    status_field,
    text_field,
)
from sortmark.specs import EntitySpec, SpecRegistry

SOURCE_KINDS = ("garage", "fleet", "retailer", "scrapyard", "manufacturer")
SOURCE_STATUSES = ("draft", "active", "retired")

TYRE_SOURCE_SPEC = EntitySpec(
    name="tyre-source",
    table="tyre_sources",
    fields=(
        code_field(),
        text_field("label"),
        choice_field("source_kind", SOURCE_KINDS, default="garage"),
        bp_field("wear_limit_bp", default=8500),
        bp_field("min_crumb_purity_bp", default=9200),
        cents_field("lot_price_cents_per_kg"),
        cents_field("crumb_price_cents_per_kg"),
        cents_field("steel_price_cents_per_kg"),
        cents_field("fluff_price_cents_per_kg"),
        status_field(SOURCE_STATUSES, "draft"),
    ),
    transitions={
        "draft": ("active", "retired"),
        "active": ("retired",),
        "retired": (),
    },
    order_by="source_kind, id",
)

WEAR_GRADES = ("retread", "standard", "shred", "reject")
TYRE_LOT_STATUSES = ("received", "graded", "shredded", "rejected")

TYRE_LOT_SPEC = EntitySpec(
    name="tyre-lot",
    table="tyre_lots",
    fields=(
        code_field(),
        facility_ref(),
        ref_field("source_id", "tyre-source"),
        optional_party_ref(),
        date_field("received_on"),
        int_field("tyre_count", minimum=0, default=0),
        int_field("gross_grams", minimum=0, default=0),
        bp_field("wear_bp"),
        int_field("usable_grams", minimum=0, default=0),
        choice_field("wear_grade", WEAR_GRADES, default="standard"),
        cents_field("price_cents_per_kg"),
        cents_field("total_cents"),
        status_field(TYRE_LOT_STATUSES, "received"),
    ),
    transitions={
        "received": ("graded", "rejected"),
        "graded": ("shredded", "rejected"),
        "shredded": (),
        "rejected": (),
    },
    order_by="received_on, id",
)

SHRED_BATCH_SPEC = EntitySpec(
    name="shred-batch",
    table="shred_batches",
    fields=(
        code_field(),
        facility_ref(),
        ref_field("tyre_lot_id", "tyre-lot"),
        date_field("shredded_on"),
        int_field("input_grams", minimum=0, default=0),
        int_field("crumb_grams", minimum=0, default=0),
        int_field("steel_grams", minimum=0, default=0),
        int_field("fluff_grams", minimum=0, default=0),
        int_field("waste_grams", minimum=0, default=0),
        bp_field("crumb_share_bp"),
        bp_field("steel_share_bp"),
        bp_field("fluff_share_bp"),
        int_field("minutes", minimum=0, default=0),
        int_field("throughput_grams_per_hour", minimum=0, default=0),
        recorded_status_field(),
    ),
    transitions=dict(RECORDED_TRANSITIONS),
    order_by="shredded_on, id",
)

PRODUCT_LOT_STATUSES = ("produced", "stored", "shipped", "rejected")
PRODUCT_LOT_TRANSITIONS = {
    "produced": ("stored", "rejected"),
    "stored": ("shipped", "rejected"),
    "shipped": (),
    "rejected": (),
}

CRUMB_LOT_SPEC = EntitySpec(
    name="crumb-lot",
    table="crumb_lots",
    fields=(
        code_field(),
        facility_ref(),
        ref_field("source_id", "tyre-source"),
        optional_ref_field("shred_batch_id", "shred-batch"),
        date_field("produced_on"),
        int_field("weight_grams", minimum=0, default=0),
        int_field("mesh_size", minimum=0, default=0),
        bp_field("purity_bp"),
        cents_field("price_cents_per_kg"),
        cents_field("total_cents"),
        status_field(PRODUCT_LOT_STATUSES, "produced"),
    ),
    transitions=dict(PRODUCT_LOT_TRANSITIONS),
    order_by="produced_on, id",
)

STEEL_WIRE_LOT_SPEC = EntitySpec(
    name="steel-wire-lot",
    table="steel_wire_lots",
    fields=(
        code_field(),
        facility_ref(),
        optional_ref_field("shred_batch_id", "shred-batch"),
        date_field("produced_on"),
        int_field("weight_grams", minimum=0, default=0),
        bp_field("purity_bp"),
        cents_field("price_cents_per_kg"),
        cents_field("total_cents"),
        status_field(PRODUCT_LOT_STATUSES, "produced"),
    ),
    transitions=dict(PRODUCT_LOT_TRANSITIONS),
    order_by="produced_on, id",
)

TEXTILE_FLUFF_LOT_SPEC = EntitySpec(
    name="textile-fluff-lot",
    table="textile_fluff_lots",
    fields=(
        code_field(),
        facility_ref(),
        optional_ref_field("shred_batch_id", "shred-batch"),
        date_field("produced_on"),
        int_field("weight_grams", minimum=0, default=0),
        bp_field("moisture_bp"),
        cents_field("price_cents_per_kg"),
        cents_field("total_cents"),
        status_field(PRODUCT_LOT_STATUSES, "produced"),
    ),
    transitions=dict(PRODUCT_LOT_TRANSITIONS),
    order_by="produced_on, id",
)

PRODUCT_KINDS = ("crumb", "steel_wire", "textile_fluff", "whole_tyre")
SHIPMENT_STATUSES = ("planned", "loaded", "dispatched", "delivered", "cancelled")

RUBBER_SHIPMENT_SPEC = EntitySpec(
    name="rubber-shipment",
    table="rubber_shipments",
    fields=(
        code_field(),
        facility_ref(),
        optional_ref_field("crumb_lot_id", "crumb-lot"),
        optional_party_ref(),
        choice_field("product_kind", PRODUCT_KINDS, default="crumb"),
        date_field("planned_on"),
        int_field("weight_grams", minimum=0, default=0),
        cents_field("price_cents_per_kg"),
        cents_field("total_cents"),
        status_field(SHIPMENT_STATUSES, "planned"),
    ),
    transitions={
        "planned": ("loaded", "cancelled"),
        "loaded": ("dispatched", "cancelled"),
        "dispatched": ("delivered",),
        "delivered": (),
        "cancelled": (),
    },
    order_by="planned_on, id",
)

TARGET_STATUSES = ("active", "met", "missed", "closed")

TYRE_TARGET_SPEC = EntitySpec(
    name="tyre-target",
    table="tyre_targets",
    fields=(
        code_field(),
        facility_ref(),
        text_field("label"),
        date_field("period_start"),
        int_field("period_days", minimum=1, default=365),
        int_field("target_grams", minimum=0, default=0),
        int_field("achieved_grams", minimum=0, default=0),
        int_field("attainment_bp", minimum=0, default=0),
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

TYRES_SPECS = (
    TYRE_SOURCE_SPEC,
    TYRE_LOT_SPEC,
    SHRED_BATCH_SPEC,
    CRUMB_LOT_SPEC,
    STEEL_WIRE_LOT_SPEC,
    TEXTILE_FLUFF_LOT_SPEC,
    RUBBER_SHIPMENT_SPEC,
    TYRE_TARGET_SPEC,
)


def register_tyres(registry: SpecRegistry) -> None:
    for spec in TYRES_SPECS:
        registry.register(spec)
