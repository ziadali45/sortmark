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
    bp_field,
    cents_field,
    choice_field,
    code_field,
    date_field,
    int_field,
    optional_ref_field,
    optional_text_field,
    ref_field,
    status_field,
    text_field,
)
from sortmark.specs import EntitySpec, SpecRegistry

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

TARIFF_STATUSES = ("draft", "active", "retired")

UTILITY_TARIFF_SPEC = EntitySpec(
    name="utility-tariff",
    table="utility_tariffs",
    fields=(
        code_field(),
        ref_field("facility_id", "facility"),
        choice_field("utility", UTILITIES, default="electricity"),
        text_field("name"),
        date_field("starts_on"),
        date_field("ends_on"),
        int_field("band1_limit_kwh", minimum=0, default=0),
        int_field("band1_millicents_per_kwh", minimum=0, default=0),
        int_field("band2_millicents_per_kwh", minimum=0, default=0),
        cents_field("standing_charge_cents_per_day"),
        cents_field("demand_cents_per_kw"),
        # Excess demand is charged at this share of the demand
        # rate; 15000 bp is one and a half times, so it may
        # exceed 10000 and is not a plain percentage field.
        int_field("excess_demand_bp", minimum=0, default=15000),
        bp_field("tax_bp"),
        status_field(TARIFF_STATUSES, "draft"),
    ),
    status_field="status",
    transitions={
        "draft": ("active", "retired"),
        "active": ("retired",),
        "retired": (),
    },
    order_by="starts_on, id",
)

BILL_STATUSES = ("received", "reconciled", "disputed", "approved", "paid")

UTILITY_BILL_SPEC = EntitySpec(
    name="utility-bill",
    table="utility_bills",
    fields=(
        code_field(),
        ref_field("meter_id", "energy-meter"),
        ref_field("tariff_id", "utility-tariff"),
        date_field("period_start"),
        date_field("period_end"),
        optional_text_field("due_on"),
        int_field("billed_kwh", minimum=0, default=0),
        int_field("metered_kwh", minimum=0, default=0),
        cents_field("billed_cents"),
        cents_field("expected_cents"),
        int_field("variance_cents", default=0),
        int_field("variance_bp", default=0),
        int_field("peak_kw", minimum=0, default=0),
        status_field(BILL_STATUSES, "received"),
    ),
    status_field="status",
    transitions={
        "received": ("reconciled", "disputed"),
        "reconciled": ("approved", "disputed"),
        "disputed": ("reconciled",),
        "approved": ("paid",),
        "paid": (),
    },
    order_by="period_start, id",
)

ALLOCATION_STATUSES = ("draft", "posted", "void")

ENERGY_ALLOCATION_SPEC = EntitySpec(
    name="energy-allocation",
    table="energy_allocations",
    fields=(
        code_field(),
        ref_field("bill_id", "utility-bill"),
        optional_ref_field("line_id", "line"),
        text_field("cost_centre"),
        int_field("weight", minimum=0, default=0),
        bp_field("share_bp"),
        int_field("allocated_kwh", minimum=0, default=0),
        cents_field("allocated_cents"),
        status_field(ALLOCATION_STATUSES, "draft"),
    ),
    status_field="status",
    transitions={
        "draft": ("posted", "void"),
        "posted": ("void",),
        "void": (),
    },
    order_by="bill_id, id",
)

DEMAND_STATUSES = ("recorded", "verified", "waived", "void")

DEMAND_EVENT_SPEC = EntitySpec(
    name="demand-event",
    table="demand_events",
    fields=(
        code_field(),
        ref_field("meter_id", "energy-meter"),
        date_field("occurred_on"),
        int_field("peak_kw", minimum=0, default=0),
        int_field("contracted_kw", minimum=0, default=0),
        int_field("excess_kw", minimum=0, default=0),
        int_field("duration_minutes", minimum=0, default=0),
        cents_field("charge_cents"),
        status_field(DEMAND_STATUSES, "recorded"),
    ),
    status_field="status",
    transitions={
        "recorded": ("verified", "waived", "void"),
        "verified": ("waived", "void"),
        "waived": (),
        "void": (),
    },
    order_by="occurred_on, id",
)

CERTIFICATE_SCHEMES = (
    "guarantee_of_origin",
    "renewable_energy_certificate",
    "power_purchase",
)

CERTIFICATE_STATUSES = ("held", "retired", "expired", "cancelled")

RENEWABLE_CERTIFICATE_SPEC = EntitySpec(
    name="renewable-certificate",
    table="renewable_certificates",
    fields=(
        code_field(),
        ref_field("facility_id", "facility"),
        choice_field("scheme", CERTIFICATE_SCHEMES, default="guarantee_of_origin"),
        int_field("vintage_year", minimum=0, default=0),
        int_field("quantity_kwh", minimum=0, default=0),
        int_field("retired_kwh", minimum=0, default=0),
        date_field("issued_on"),
        date_field("expires_on"),
        optional_text_field("retired_on"),
        status_field(CERTIFICATE_STATUSES, "held"),
    ),
    status_field="status",
    transitions={
        "held": ("retired", "expired", "cancelled"),
        "retired": (),
        "expired": (),
        "cancelled": (),
    },
    order_by="expires_on, id",
)

CARBON_STATUSES = ("draft", "posted", "void")

CARBON_ENTRY_SPEC = EntitySpec(
    name="carbon-entry",
    table="carbon_entries",
    fields=(
        code_field(),
        ref_field("facility_id", "facility"),
        date_field("period_start"),
        date_field("period_end"),
        int_field("energy_kwh", minimum=0, default=0),
        int_field("processed_kg", minimum=0, default=0),
        int_field("emission_factor_g_per_kwh", minimum=0, default=0),
        int_field("co2_grams", minimum=0, default=0),
        int_field("intensity_g_per_tonne", minimum=0, default=0),
        status_field(CARBON_STATUSES, "draft"),
    ),
    status_field="status",
    transitions={
        "draft": ("posted", "void"),
        "posted": ("void",),
        "void": (),
    },
    order_by="period_start, id",
)

TARGET_STATUSES = ("draft", "active", "met", "missed", "cancelled")

ENERGY_TARGET_SPEC = EntitySpec(
    name="energy-target",
    table="energy_targets",
    fields=(
        code_field(),
        ref_field("facility_id", "facility"),
        choice_field("utility", UTILITIES, default="electricity"),
        date_field("period_start"),
        date_field("period_end"),
        int_field("target_kwh", minimum=0, default=0),
        int_field("actual_kwh", minimum=0, default=0),
        int_field("variance_kwh", default=0),
        int_field("variance_bp", default=0),
        status_field(TARGET_STATUSES, "draft"),
    ),
    status_field="status",
    transitions={
        "draft": ("active", "cancelled"),
        "active": ("met", "missed", "cancelled"),
        "met": (),
        "missed": (),
        "cancelled": (),
    },
    order_by="period_start, id",
)

ENERGY_SPECS = (
    ENERGY_METER_SPEC,
    METER_READING_SPEC,
    UTILITY_TARIFF_SPEC,
    UTILITY_BILL_SPEC,
    ENERGY_ALLOCATION_SPEC,
    DEMAND_EVENT_SPEC,
    RENEWABLE_CERTIFICATE_SPEC,
    CARBON_ENTRY_SPEC,
    ENERGY_TARGET_SPEC,
)


def register_energy(registry: SpecRegistry) -> None:
    for spec in ENERGY_SPECS:
        registry.register(spec)
