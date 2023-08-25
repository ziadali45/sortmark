"""Energy and utilities schema.

Migration versions are global and append-only; the energy slice
owns versions 33 to 35. A materials recovery plant meters each
utility (electricity, gas, water, diesel) at each facility, reads
the register, prices consumption through a banded tariff, and
reconciles the supplier bill against what was metered before the
cost is allocated to cost centres. Peak demand events, renewable
certificates, a carbon ledger and consumption targets sit
alongside. Energy is integer
kWh, demand integer kW, money integer cents, tariff unit prices
integer milli-cents per kWh (so a 24.375 cent rate is exact), and
shares integer basis points throughout. References are real
foreign keys; optional links are nullable rather than sentinel ids.
"""

from __future__ import annotations

from sortmark.store import Migration

ENERGY_MIGRATIONS: tuple[Migration, ...] = (
    (
        33,
        [
            "CREATE TABLE energy_meters ("
            "id INTEGER PRIMARY KEY, "
            "code TEXT NOT NULL UNIQUE, "
            "facility_id INTEGER NOT NULL REFERENCES facilities(id), "
            "utility TEXT NOT NULL DEFAULT 'electricity', "
            "name TEXT NOT NULL, "
            "serial_ref TEXT NOT NULL DEFAULT '', "
            "rollover_modulus_kwh INTEGER NOT NULL DEFAULT 0, "
            "multiplier INTEGER NOT NULL DEFAULT 1, "
            "contracted_kw INTEGER NOT NULL DEFAULT 0, "
            "installed_on TEXT NOT NULL, "
            "status TEXT NOT NULL DEFAULT 'active')",
            "CREATE TABLE meter_readings ("
            "id INTEGER PRIMARY KEY, "
            "code TEXT NOT NULL UNIQUE, "
            "meter_id INTEGER NOT NULL REFERENCES energy_meters(id), "
            "read_on TEXT NOT NULL, "
            "register_kwh INTEGER NOT NULL DEFAULT 0, "
            "previous_register_kwh INTEGER NOT NULL DEFAULT 0, "
            "consumption_kwh INTEGER NOT NULL DEFAULT 0, "
            "kind TEXT NOT NULL DEFAULT 'actual', "
            "status TEXT NOT NULL DEFAULT 'recorded')",
            "CREATE INDEX idx_energy_meters_facility "
            "ON energy_meters (facility_id, utility, status)",
            "CREATE INDEX idx_meter_readings_meter "
            "ON meter_readings (meter_id, read_on)",
            "CREATE INDEX idx_meter_readings_status "
            "ON meter_readings (status, read_on)",
        ],
    ),
    (
        34,
        [
            "CREATE TABLE utility_tariffs ("
            "id INTEGER PRIMARY KEY, "
            "code TEXT NOT NULL UNIQUE, "
            "facility_id INTEGER NOT NULL REFERENCES facilities(id), "
            "utility TEXT NOT NULL DEFAULT 'electricity', "
            "name TEXT NOT NULL, "
            "starts_on TEXT NOT NULL, "
            "ends_on TEXT NOT NULL, "
            "band1_limit_kwh INTEGER NOT NULL DEFAULT 0, "
            "band1_millicents_per_kwh INTEGER NOT NULL DEFAULT 0, "
            "band2_millicents_per_kwh INTEGER NOT NULL DEFAULT 0, "
            "standing_charge_cents_per_day INTEGER NOT NULL DEFAULT 0, "
            "demand_cents_per_kw INTEGER NOT NULL DEFAULT 0, "
            "excess_demand_bp INTEGER NOT NULL DEFAULT 15000, "
            "tax_bp INTEGER NOT NULL DEFAULT 0, "
            "status TEXT NOT NULL DEFAULT 'draft')",
            "CREATE TABLE utility_bills ("
            "id INTEGER PRIMARY KEY, "
            "code TEXT NOT NULL UNIQUE, "
            "meter_id INTEGER NOT NULL REFERENCES energy_meters(id), "
            "tariff_id INTEGER NOT NULL REFERENCES utility_tariffs(id), "
            "period_start TEXT NOT NULL, "
            "period_end TEXT NOT NULL, "
            "due_on TEXT NOT NULL DEFAULT '', "
            "billed_kwh INTEGER NOT NULL DEFAULT 0, "
            "metered_kwh INTEGER NOT NULL DEFAULT 0, "
            "billed_cents INTEGER NOT NULL DEFAULT 0, "
            "expected_cents INTEGER NOT NULL DEFAULT 0, "
            "variance_cents INTEGER NOT NULL DEFAULT 0, "
            "variance_bp INTEGER NOT NULL DEFAULT 0, "
            "peak_kw INTEGER NOT NULL DEFAULT 0, "
            "status TEXT NOT NULL DEFAULT 'received')",
            "CREATE INDEX idx_utility_tariffs_facility "
            "ON utility_tariffs (facility_id, utility, status)",
            "CREATE INDEX idx_utility_bills_meter "
            "ON utility_bills (meter_id, period_start)",
            "CREATE INDEX idx_utility_bills_status "
            "ON utility_bills (status, due_on)",
            "CREATE INDEX idx_utility_bills_tariff ON utility_bills (tariff_id)",
        ],
    ),
    (
        35,
        [
            "CREATE TABLE energy_allocations ("
            "id INTEGER PRIMARY KEY, "
            "code TEXT NOT NULL UNIQUE, "
            "bill_id INTEGER NOT NULL REFERENCES utility_bills(id), "
            "line_id INTEGER REFERENCES sorting_lines(id), "
            "cost_centre TEXT NOT NULL, "
            "weight INTEGER NOT NULL DEFAULT 0, "
            "share_bp INTEGER NOT NULL DEFAULT 0, "
            "allocated_kwh INTEGER NOT NULL DEFAULT 0, "
            "allocated_cents INTEGER NOT NULL DEFAULT 0, "
            "status TEXT NOT NULL DEFAULT 'draft')",
            "CREATE TABLE demand_events ("
            "id INTEGER PRIMARY KEY, "
            "code TEXT NOT NULL UNIQUE, "
            "meter_id INTEGER NOT NULL REFERENCES energy_meters(id), "
            "occurred_on TEXT NOT NULL, "
            "peak_kw INTEGER NOT NULL DEFAULT 0, "
            "contracted_kw INTEGER NOT NULL DEFAULT 0, "
            "excess_kw INTEGER NOT NULL DEFAULT 0, "
            "duration_minutes INTEGER NOT NULL DEFAULT 0, "
            "charge_cents INTEGER NOT NULL DEFAULT 0, "
            "status TEXT NOT NULL DEFAULT 'recorded')",
            "CREATE TABLE renewable_certificates ("
            "id INTEGER PRIMARY KEY, "
            "code TEXT NOT NULL UNIQUE, "
            "facility_id INTEGER NOT NULL REFERENCES facilities(id), "
            "scheme TEXT NOT NULL DEFAULT 'guarantee_of_origin', "
            "vintage_year INTEGER NOT NULL DEFAULT 0, "
            "quantity_kwh INTEGER NOT NULL DEFAULT 0, "
            "retired_kwh INTEGER NOT NULL DEFAULT 0, "
            "issued_on TEXT NOT NULL, "
            "expires_on TEXT NOT NULL, "
            "retired_on TEXT NOT NULL DEFAULT '', "
            "status TEXT NOT NULL DEFAULT 'held')",
            "CREATE TABLE carbon_entries ("
            "id INTEGER PRIMARY KEY, "
            "code TEXT NOT NULL UNIQUE, "
            "facility_id INTEGER NOT NULL REFERENCES facilities(id), "
            "period_start TEXT NOT NULL, "
            "period_end TEXT NOT NULL, "
            "energy_kwh INTEGER NOT NULL DEFAULT 0, "
            "processed_kg INTEGER NOT NULL DEFAULT 0, "
            "emission_factor_g_per_kwh INTEGER NOT NULL DEFAULT 0, "
            "co2_grams INTEGER NOT NULL DEFAULT 0, "
            "intensity_g_per_tonne INTEGER NOT NULL DEFAULT 0, "
            "status TEXT NOT NULL DEFAULT 'draft')",
            "CREATE INDEX idx_energy_allocations_bill "
            "ON energy_allocations (bill_id, status)",
            "CREATE INDEX idx_energy_allocations_centre "
            "ON energy_allocations (cost_centre, status)",
            "CREATE INDEX idx_demand_events_meter "
            "ON demand_events (meter_id, occurred_on)",
            "CREATE INDEX idx_renewable_certificates_facility "
            "ON renewable_certificates (facility_id, status, expires_on)",
            "CREATE TABLE energy_targets ("
            "id INTEGER PRIMARY KEY, "
            "code TEXT NOT NULL UNIQUE, "
            "facility_id INTEGER NOT NULL REFERENCES facilities(id), "
            "utility TEXT NOT NULL DEFAULT 'electricity', "
            "period_start TEXT NOT NULL, "
            "period_end TEXT NOT NULL, "
            "target_kwh INTEGER NOT NULL DEFAULT 0, "
            "actual_kwh INTEGER NOT NULL DEFAULT 0, "
            "variance_kwh INTEGER NOT NULL DEFAULT 0, "
            "variance_bp INTEGER NOT NULL DEFAULT 0, "
            "status TEXT NOT NULL DEFAULT 'draft')",
            "CREATE INDEX idx_energy_targets_facility "
            "ON energy_targets (facility_id, utility, status)",
            "CREATE INDEX idx_energy_targets_period "
            "ON energy_targets (period_start, period_end)",
            "CREATE INDEX idx_carbon_entries_facility "
            "ON carbon_entries (facility_id, period_start)",
            "CREATE INDEX idx_carbon_entries_status "
            "ON carbon_entries (status, period_start)",
            "CREATE INDEX idx_energy_allocations_line "
            "ON energy_allocations (line_id, status)",
            "CREATE INDEX idx_demand_events_status "
            "ON demand_events (status, occurred_on)",
            "CREATE INDEX idx_meter_readings_kind "
            "ON meter_readings (kind, status, read_on)",
            "CREATE INDEX idx_utility_bills_period "
            "ON utility_bills (period_start, period_end)",
        ],
    ),
)
