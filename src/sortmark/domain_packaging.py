"""Packaging entity specs: film, wire, pallets, labels, counts.

Bales leave wrapped, strapped and labelled, so packaging stock
is tracked like material stock: items carry an on-hand balance
and reorder level, batches arrive from suppliers and are issued
oldest first, usage is recorded against the bales it wrapped,
pallet pools track deposits, and counts reconcile book against
shelf. Quantities are whole units of each item's own measure.
"""

from __future__ import annotations

from sortmark.spec_helpers import (
    cents_field,
    choice_field,
    code_field,
    date_field,
    facility_ref,
    int_field,
    material_ref,
    optional_material_ref,
    optional_party_ref,
    optional_ref_field,
    optional_text_field,
    party_ref,
    recorded_status_field,
    ref_field,
    status_field,
    text_field,
)
from sortmark.specs import EntitySpec, SpecRegistry

PACKAGING_KINDS = ("film", "wire", "strapping", "pallet", "label", "bag")
PACKAGING_UNITS = ("roll", "kg", "each", "box")
ITEM_STATUSES = ("active", "retired")

PACKAGING_ITEM_SPEC = EntitySpec(
    name="packaging-item",
    table="packaging_items",
    fields=(
        code_field(),
        facility_ref(),
        text_field("label"),
        choice_field("kind", PACKAGING_KINDS, default="film"),
        choice_field("unit", PACKAGING_UNITS, default="roll"),
        int_field("on_hand", minimum=0, default=0),
        int_field("reorder_level", minimum=0, default=0),
        cents_field("unit_cost_cents"),
        status_field(ITEM_STATUSES, "active"),
    ),
    transitions={"active": ("retired",), "retired": ("active",)},
    order_by="label, id",
)

BATCH_STATUSES = ("available", "depleted", "expired", "quarantined")

PACKAGING_BATCH_SPEC = EntitySpec(
    name="packaging-batch",
    table="packaging_batches",
    fields=(
        code_field(),
        ref_field("item_id", "packaging-item"),
        optional_party_ref(),
        date_field("received_on"),
        int_field("quantity", minimum=0, default=0),
        int_field("quantity_remaining", minimum=0, default=0),
        cents_field("unit_cost_cents"),
        optional_text_field("expires_on"),
        status_field(BATCH_STATUSES, "available"),
    ),
    transitions={
        "available": ("depleted", "expired", "quarantined"),
        "depleted": (),
        "expired": (),
        "quarantined": ("available", "expired"),
    },
    order_by="received_on, id",
)

PACKAGING_USAGE_SPEC = EntitySpec(
    name="packaging-usage",
    table="packaging_usages",
    fields=(
        code_field(),
        ref_field("item_id", "packaging-item"),
        optional_material_ref(),
        date_field("used_on"),
        int_field("quantity", minimum=0, default=0),
        int_field("bales_produced", minimum=0, default=0),
        int_field("waste_quantity", minimum=0, default=0),
        recorded_status_field(),
    ),
    transitions={
        "recorded": ("verified", "void"),
        "verified": ("void",),
        "void": (),
    },
    order_by="used_on, id",
)

POOL_STATUSES = ("active", "closed")

PALLET_POOL_SPEC = EntitySpec(
    name="pallet-pool",
    table="pallet_pools",
    fields=(
        code_field(),
        facility_ref(),
        optional_party_ref(),
        text_field("label"),
        int_field("on_hand", minimum=0, default=0),
        int_field("damaged", minimum=0, default=0),
        cents_field("deposit_cents"),
        status_field(POOL_STATUSES, "active"),
    ),
    transitions={"active": ("closed",), "closed": ("active",)},
    order_by="label, id",
)

LABEL_BATCH_STATUSES = ("open", "closed")

LABEL_BATCH_SPEC = EntitySpec(
    name="label-batch",
    table="label_batches",
    fields=(
        code_field(),
        facility_ref(),
        material_ref(),
        date_field("printed_on"),
        int_field("labels_printed", minimum=0, default=0),
        int_field("labels_used", minimum=0, default=0),
        int_field("labels_void", minimum=0, default=0),
        status_field(LABEL_BATCH_STATUSES, "open"),
    ),
    transitions={"open": ("closed",), "closed": ()},
    order_by="printed_on, id",
)

WRAP_RESULTS = ("pass", "fail")

WRAP_CHECK_SPEC = EntitySpec(
    name="wrap-check",
    table="wrap_checks",
    fields=(
        code_field(),
        facility_ref(),
        optional_ref_field("bale_id", "bale"),
        date_field("checked_on"),
        text_field("checker"),
        int_field("layers", minimum=0, default=0),
        int_field("required_layers", minimum=0, default=0),
        int_field("tension_bp", minimum=0, default=0),
        choice_field("result", WRAP_RESULTS, default="pass"),
        recorded_status_field(),
    ),
    transitions={
        "recorded": ("verified", "void"),
        "verified": ("void",),
        "void": (),
    },
    order_by="checked_on, id",
)

COUNT_STATUSES = ("planned", "counting", "reconciled", "cancelled")

PACKAGING_COUNT_SPEC = EntitySpec(
    name="packaging-count",
    table="packaging_counts",
    fields=(
        code_field(),
        ref_field("item_id", "packaging-item"),
        date_field("counted_on"),
        text_field("counter"),
        int_field("book_quantity", minimum=0, default=0),
        int_field("counted_quantity", minimum=0, default=0),
        int_field("variance", default=0),
        status_field(COUNT_STATUSES, "planned"),
    ),
    transitions={
        "planned": ("counting", "cancelled"),
        "counting": ("reconciled", "cancelled"),
        "reconciled": (),
        "cancelled": (),
    },
    order_by="counted_on, id",
)

RETURN_STATUSES = ("raised", "collected", "credited", "cancelled")

SUPPLIER_RETURN_SPEC = EntitySpec(
    name="supplier-return",
    table="supplier_returns",
    fields=(
        code_field(),
        ref_field("item_id", "packaging-item"),
        party_ref(),
        date_field("returned_on"),
        int_field("quantity", minimum=0, default=0),
        cents_field("credit_cents"),
        text_field("reason"),
        status_field(RETURN_STATUSES, "raised"),
    ),
    transitions={
        "raised": ("collected", "cancelled"),
        "collected": ("credited",),
        "credited": (),
        "cancelled": (),
    },
    order_by="returned_on, id",
)

PACKAGING_SPECS = (
    PACKAGING_ITEM_SPEC,
    PACKAGING_BATCH_SPEC,
    PACKAGING_USAGE_SPEC,
    PALLET_POOL_SPEC,
    LABEL_BATCH_SPEC,
    WRAP_CHECK_SPEC,
    PACKAGING_COUNT_SPEC,
    SUPPLIER_RETURN_SPEC,
)


def register_packaging(registry: SpecRegistry) -> None:
    for spec in PACKAGING_SPECS:
        registry.register(spec)
