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
