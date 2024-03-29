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
    optional_material_ref,
    optional_party_ref,
    optional_text_field,
    recorded_status_field,
    ref_field,
    status_field,
    text_field,
)
from sortmark.specs import EntitySpec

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
