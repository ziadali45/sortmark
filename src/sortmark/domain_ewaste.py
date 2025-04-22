"""E-waste dismantling entity specs: intakes to destruction certs.

Devices arrive as intakes, are torn down in dismantle batches,
and leave as circuit-board, battery and cable lots, manifested
hazardous components and outbound shipments; data-bearing units
get a destruction certificate. Weights are integer grams, shares
integer basis points and money integer cents.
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
    optional_party_ref,
    optional_ref_field,
    ref_field,
    status_field,
    text_field,
)
from sortmark.specs import EntitySpec, SpecRegistry

DEVICE_CATEGORIES = (
    "computer",
    "laptop",
    "phone",
    "tablet",
    "monitor",
    "printer",
    "server",
    "appliance",
    "mixed",
)
INTAKE_STATUSES = (
    "received",
    "accepted",
    "quarantined",
    "rejected",
    "dismantled",
    "closed",
)


DEVICE_INTAKE_SPEC = EntitySpec(
    name="device-intake",
    table="device_intakes",
    fields=(
        code_field(),
        facility_ref(),
        optional_party_ref(),
        text_field("label"),
        choice_field("category", DEVICE_CATEGORIES, default="mixed"),
        date_field("received_on"),
        int_field("units", minimum=0, default=0),
        int_field("gross_grams", minimum=0, default=0),
        int_field("data_bearing_units", minimum=0, default=0),
        int_field("battery_units", minimum=0, default=0),
        bp_field("hazardous_bp"),
        bp_field("contamination_bp"),
        int_field("expected_recovered_grams", minimum=0, default=0),
        cents_field("total_cents"),
        status_field(INTAKE_STATUSES, "received"),
    ),
    transitions={
        "received": ("accepted", "quarantined", "rejected"),
        "accepted": ("quarantined", "dismantled", "closed"),
        "quarantined": ("accepted", "rejected"),
        "rejected": (),
        "dismantled": ("closed",),
        "closed": (),
    },
    order_by="received_on, id",
)

BATCH_STATUSES = ("planned", "in_progress", "completed", "cancelled")

DISMANTLE_BATCH_SPEC = EntitySpec(
    name="dismantle-batch",
    table="dismantle_batches",
    fields=(
        code_field(),
        facility_ref(),
        optional_ref_field("device_intake_id", "device-intake"),
        text_field("label"),
        date_field("started_on"),
        text_field("operator"),
        int_field("input_grams", minimum=0, default=0),
        int_field("recovered_grams", minimum=0, default=0),
        int_field("residue_grams", minimum=0, default=0),
        int_field("hazardous_grams", minimum=0, default=0),
        int_field("units_processed", minimum=0, default=0),
        status_field(BATCH_STATUSES, "planned"),
    ),
    transitions={
        "planned": ("in_progress", "completed", "cancelled"),
        "in_progress": ("completed", "cancelled"),
        "completed": (),
        "cancelled": (),
    },
    order_by="started_on, id",
)

BOARD_GRADES = ("server", "telecom", "motherboard", "peripheral", "mixed")
LOT_STATUSES = ("stored", "reserved", "shipped", "rejected")
LOT_TRANSITIONS = {
    "stored": ("reserved", "rejected"),
    "reserved": ("shipped", "stored"),
    "shipped": (),
    "rejected": (),
}

CIRCUIT_BOARD_LOT_SPEC = EntitySpec(
    name="circuit-board-lot",
    table="circuit_board_lots",
    fields=(
        code_field(),
        facility_ref(),
        optional_ref_field("dismantle_batch_id", "dismantle-batch"),
        text_field("label"),
        choice_field("grade", BOARD_GRADES, default="mixed"),
        int_field("grams", minimum=0, default=0),
        bp_field("contamination_bp"),
        int_field("price_cents_per_kg", minimum=0, default=0),
        cents_field("total_cents"),
        status_field(LOT_STATUSES, "stored"),
    ),
    transitions=dict(LOT_TRANSITIONS),
    order_by="id",
)

BATTERY_CHEMISTRIES = (
    "lithium_ion",
    "lithium_polymer",
    "nickel_cadmium",
    "nickel_metal_hydride",
    "lead_acid",
    "alkaline",
    "mixed",
)
HAZARD_CLASSES = ("low", "moderate", "high", "critical")
BATTERY_STATUSES = ("stored", "quarantined", "shipped", "disposed")

BATTERY_LOT_SPEC = EntitySpec(
    name="battery-lot",
    table="battery_lots",
    fields=(
        code_field(),
        facility_ref(),
        optional_ref_field("dismantle_batch_id", "dismantle-batch"),
        text_field("label"),
        choice_field("chemistry", BATTERY_CHEMISTRIES, default="mixed"),
        int_field("units", minimum=0, default=0),
        int_field("grams", minimum=0, default=0),
        int_field("damaged_units", minimum=0, default=0),
        bp_field("state_of_charge_bp"),
        choice_field("hazard_class", HAZARD_CLASSES, default="low"),
        cents_field("total_cents"),
        status_field(BATTERY_STATUSES, "stored"),
    ),
    transitions={
        "stored": ("quarantined", "shipped", "disposed"),
        "quarantined": ("stored", "shipped", "disposed"),
        "shipped": (),
        "disposed": (),
    },
    order_by="id",
)

CABLE_TYPES = ("copper", "aluminium", "mixed", "fibre")

CABLE_LOT_SPEC = EntitySpec(
    name="cable-lot",
    table="cable_lots",
    fields=(
        code_field(),
        facility_ref(),
        optional_ref_field("dismantle_batch_id", "dismantle-batch"),
        text_field("label"),
        choice_field("cable_type", CABLE_TYPES, default="mixed"),
        int_field("grams", minimum=0, default=0),
        bp_field("copper_bp"),
        bp_field("insulation_bp"),
        int_field("price_cents_per_kg", minimum=0, default=0),
        cents_field("total_cents"),
        status_field(LOT_STATUSES, "stored"),
    ),
    transitions=dict(LOT_TRANSITIONS),
    order_by="id",
)

HAZARDOUS_KINDS = (
    "mercury_lamp",
    "crt",
    "capacitor",
    "toner",
    "refrigerant",
    "lead_glass",
    "other",
)
HAZARDOUS_STATUSES = ("stored", "quarantined", "manifested", "disposed")

HAZARDOUS_COMPONENT_SPEC = EntitySpec(
    name="hazardous-component",
    table="hazardous_components",
    fields=(
        code_field(),
        facility_ref(),
        optional_ref_field("dismantle_batch_id", "dismantle-batch"),
        text_field("label"),
        choice_field("kind", HAZARDOUS_KINDS, default="other"),
        int_field("units", minimum=0, default=0),
        int_field("grams", minimum=0, default=0),
        int_field("disposal_cents_per_kg", minimum=0, default=0),
        cents_field("total_cents"),
        status_field(HAZARDOUS_STATUSES, "stored"),
    ),
    transitions={
        "stored": ("quarantined", "manifested"),
        "quarantined": ("stored", "manifested"),
        "manifested": ("disposed",),
        "disposed": (),
    },
    order_by="id",
)

SHIPMENT_STATUSES = ("planned", "dispatched", "delivered", "cancelled")

EWASTE_SHIPMENT_SPEC = EntitySpec(
    name="ewaste-shipment",
    table="ewaste_shipments",
    fields=(
        code_field(),
        facility_ref(),
        optional_party_ref(),
        text_field("label"),
        text_field("destination"),
        date_field("shipped_on"),
        int_field("grams", minimum=0, default=0),
        cents_field("value_cents"),
        cents_field("freight_cents"),
        bp_field("handling_bp"),
        cents_field("total_cents"),
        status_field(SHIPMENT_STATUSES, "planned"),
    ),
    transitions={
        "planned": ("dispatched", "cancelled"),
        "dispatched": ("delivered",),
        "delivered": (),
        "cancelled": (),
    },
    order_by="shipped_on, id",
)

DESTRUCTION_METHODS = ("shred", "degauss", "wipe", "crush")
CERT_STATUSES = ("draft", "issued", "revoked")

DATA_DESTRUCTION_CERT_SPEC = EntitySpec(
    name="data-destruction-cert",
    table="data_destruction_certs",
    fields=(
        code_field(),
        facility_ref(),
        ref_field("device_intake_id", "device-intake"),
        text_field("label"),
        choice_field("method", DESTRUCTION_METHODS, default="shred"),
        int_field("units", minimum=0, default=0),
        date_field("destroyed_on"),
        int_field("fee_cents_per_unit", minimum=0, default=0),
        cents_field("total_cents"),
        status_field(CERT_STATUSES, "draft"),
    ),
    transitions={
        "draft": ("issued", "revoked"),
        "issued": ("revoked",),
        "revoked": (),
    },
    order_by="destroyed_on, id",
)

EWASTE_SPECS = (
    DEVICE_INTAKE_SPEC,
    DISMANTLE_BATCH_SPEC,
    CIRCUIT_BOARD_LOT_SPEC,
    BATTERY_LOT_SPEC,
    CABLE_LOT_SPEC,
    HAZARDOUS_COMPONENT_SPEC,
    EWASTE_SHIPMENT_SPEC,
    DATA_DESTRUCTION_CERT_SPEC,
)


def register_ewaste(registry: SpecRegistry) -> None:
    for spec in EWASTE_SPECS:
        registry.register(spec)
