"""Energy and utilities entity specs.

A meter belongs to a facility and measures one utility; its
register rolls over at ``rollover_modulus_kwh`` (zero means the
register never wraps in practice) and each register unit is
``multiplier`` kWh for current-transformer meters. Readings carry
the register value and the consumption the domain computed from
the previous reading, so a bill can be checked against metered
kWh without re-deriving history. Tariffs price kWh in two bands
at milli-cent precision plus a daily standing charge, a demand
charge per kW and tax in basis points. Bills reconcile billed
against expected; allocations split a bill across cost centres;
demand events record peak kW against the contracted capacity;
renewable certificates are held, partly retired, then retired;
carbon entries turn kWh and processed kilograms into an intensity
per tonne. Status moves only through the declared transitions.
"""

from __future__ import annotations

from sortmark.spec_helpers import (
    choice_field,
    code_field,
    date_field,
    int_field,
    optional_text_field,
    ref_field,
    status_field,
    text_field,
)
from sortmark.specs import EntitySpec

UTILITIES = ("electricity", "gas", "water", "diesel")

METER_STATUSES = ("active", "faulty", "retired")

ENERGY_METER_SPEC = EntitySpec(
    name="energy-meter",
    table="energy_meters",
    fields=(
        code_field(),
        ref_field("facility_id", "facility"),
        choice_field("utility", UTILITIES, default="electricity"),
        text_field("name"),
        optional_text_field("serial_ref"),
        int_field("rollover_modulus_kwh", minimum=0, default=0),
        int_field("multiplier", minimum=1, default=1),
        int_field("contracted_kw", minimum=0, default=0),
        date_field("installed_on"),
        status_field(METER_STATUSES, "active"),
    ),
    status_field="status",
    transitions={
        "active": ("faulty", "retired"),
        "faulty": ("active", "retired"),
        "retired": (),
    },
    order_by="facility_id, utility, id",
)

READING_KINDS = ("actual", "estimated")

READING_STATUSES = ("recorded", "verified", "void")

METER_READING_SPEC = EntitySpec(
    name="meter-reading",
    table="meter_readings",
    fields=(
        code_field(),
        ref_field("meter_id", "energy-meter"),
        date_field("read_on"),
        int_field("register_kwh", minimum=0, default=0),
        int_field("previous_register_kwh", minimum=0, default=0),
        int_field("consumption_kwh", minimum=0, default=0),
        choice_field("kind", READING_KINDS, default="actual"),
        status_field(READING_STATUSES, "recorded"),
    ),
    status_field="status",
    transitions={
        "recorded": ("verified", "void"),
        "verified": ("void",),
        "void": (),
    },
    order_by="read_on, id",
)
