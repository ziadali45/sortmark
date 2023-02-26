"""Outbound logistics entity specs: carriers, rates, units, bookings.

A carrier is the haulier party that moves finished bales, with the
licence and insurance dates dispatch checks before a truck leaves.
A haulage rate prices one lane in integer cents per tonne-kilometre
over a validity window. A transport unit is the trailer or
container loaded at the gate. Dispatch bookings, their allocated
bales, unit movements and the export document checklist are
declared below the first three specs. Shipments, bales and parties
are referenced, never duplicated: logistics moves what operations
produced and commercial sold.
"""

from __future__ import annotations

from sortmark.spec_helpers import (
    bp_field,
    cents_field,
    choice_field,
    code_field,
    date_field,
    int_field,
    kg_field,
    optional_ref_field,
    optional_text_field,
    ref_field,
    status_field,
    text_field,
)
from sortmark.specs import EntitySpec

CARRIER_MODES = ("road", "rail", "sea")

CARRIER_SPEC = EntitySpec(
    name="carrier",
    table="carriers",
    fields=(
        code_field(),
        ref_field("party_id", "party"),
        choice_field("mode", CARRIER_MODES, default="road"),
        optional_text_field("licence_ref"),
        optional_text_field("licence_expires_on"),
        optional_text_field("insurance_expires_on"),
        kg_field("max_payload_kg", default=0),
        status_field(("active", "suspended", "retired"), "active"),
    ),
    status_field="status",
    transitions={
        "active": ("suspended", "retired"),
        "suspended": ("active", "retired"),
        "retired": (),
    },
)

HAULAGE_RATE_SPEC = EntitySpec(
    name="haulage-rate",
    table="haulage_rates",
    fields=(
        code_field(),
        ref_field("carrier_id", "carrier"),
        optional_ref_field("facility_id", "facility"),
        text_field("origin"),
        text_field("destination"),
        int_field("distance_km", minimum=1),
        cents_field("rate_cents_per_tonne_km"),
        cents_field("min_charge_cents"),
        bp_field("fuel_surcharge_bp"),
        date_field("valid_from"),
        date_field("valid_to"),
        status_field(("draft", "active", "expired", "superseded"), "draft"),
    ),
    status_field="status",
    transitions={
        "draft": ("active", "superseded"),
        "active": ("expired", "superseded"),
        "expired": (),
        "superseded": (),
    },
    order_by="valid_from, id",
)

UNIT_KINDS = ("trailer", "container", "tanker", "skip")

TRANSPORT_UNIT_SPEC = EntitySpec(
    name="transport-unit",
    table="transport_units",
    fields=(
        code_field(),
        optional_ref_field("carrier_id", "carrier"),
        optional_ref_field("facility_id", "facility"),
        choice_field("kind", UNIT_KINDS, default="trailer"),
        kg_field("capacity_kg", default=0),
        kg_field("tare_kg", default=0),
        status_field(
            ("available", "loading", "in_transit", "maintenance", "retired"),
            "available",
        ),
    ),
    status_field="status",
    transitions={
        "available": ("loading", "maintenance", "retired"),
        "loading": ("in_transit", "available", "maintenance"),
        "in_transit": ("available", "maintenance"),
        "maintenance": ("available", "retired"),
        "retired": (),
    },
)
