"""Fleet and fuel entity specs: tanks, issues, inspections, tyres.

The yard fleet burns diesel from bunded tanks: deliveries fill a
tank, issues draw it down against a vehicle and its odometer, and
the level is the exact running balance of both. Odometer readings
anchor consumption, vehicle inspections score daily checks, tyre
records track tread against the legal minimum, fleet services fall
due by date or distance whichever lands first, and driver licence
checks expire on a known date. Volumes are whole litres, tread is
tenths of a millimetre, money integer cents.
"""

from __future__ import annotations

from sortmark.spec_helpers import (
    cents_field,
    choice_field,
    code_field,
    date_field,
    facility_ref,
    int_field,
    optional_party_ref,
    optional_text_field,
    recorded_status_field,
    ref_field,
    status_field,
    text_field,
)
from sortmark.specs import EntitySpec

FUEL_KINDS = ("diesel", "petrol", "adblue", "kerosene")
TANK_STATUSES = ("active", "maintenance", "retired")

FUEL_TANK_SPEC = EntitySpec(
    name="fuel-tank",
    table="fuel_tanks",
    fields=(
        code_field(),
        facility_ref(),
        choice_field("fuel_kind", FUEL_KINDS, default="diesel"),
        int_field("capacity_litres", minimum=1, default=1000),
        int_field("level_litres", minimum=0, default=0),
        int_field("reorder_litres", minimum=0, default=0),
        cents_field("last_cost_cents_per_litre"),
        status_field(TANK_STATUSES, "active"),
    ),
    transitions={
        "active": ("maintenance", "retired"),
        "maintenance": ("active", "retired"),
        "retired": (),
    },
    order_by="fuel_kind, id",
)

DELIVERY_STATUSES = ("scheduled", "received", "rejected")

FUEL_DELIVERY_SPEC = EntitySpec(
    name="fuel-delivery",
    table="fuel_deliveries",
    fields=(
        code_field(),
        ref_field("tank_id", "fuel-tank"),
        optional_party_ref(),
        date_field("delivered_on"),
        int_field("litres", minimum=1, default=1),
        cents_field("unit_cost_cents"),
        cents_field("total_cents"),
        optional_text_field("delivery_ref"),
        status_field(DELIVERY_STATUSES, "scheduled"),
    ),
    transitions={
        "scheduled": ("received", "rejected"),
        "received": (),
        "rejected": (),
    },
    order_by="delivered_on, id",
)

FUEL_ISSUE_SPEC = EntitySpec(
    name="fuel-issue",
    table="fuel_issues",
    fields=(
        code_field(),
        ref_field("tank_id", "fuel-tank"),
        ref_field("vehicle_id", "vehicle"),
        date_field("issued_on"),
        int_field("litres", minimum=1, default=1),
        int_field("odometer_km", minimum=0, default=0),
        text_field("driver_name"),
        cents_field("cost_cents"),
        recorded_status_field(),
    ),
    transitions={
        "recorded": ("verified", "void"),
        "verified": ("void",),
        "void": (),
    },
    order_by="issued_on, id",
)

ODOMETER_SOURCES = ("fuel_issue", "inspection", "service", "manual")

ODOMETER_READING_SPEC = EntitySpec(
    name="odometer-reading",
    table="odometer_readings",
    fields=(
        code_field(),
        ref_field("vehicle_id", "vehicle"),
        date_field("read_on"),
        int_field("odometer_km", minimum=0, default=0),
        choice_field("source", ODOMETER_SOURCES, default="manual"),
        recorded_status_field(),
    ),
    transitions={
        "recorded": ("verified", "void"),
        "verified": ("void",),
        "void": (),
    },
    order_by="read_on, id",
)
