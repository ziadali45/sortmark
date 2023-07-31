"""Energy and utilities schema.

Migration versions are global and append-only; the energy slice
owns versions 33 to 35. A materials recovery plant meters each
utility (electricity, gas, water, diesel) at each facility, reads
the register, prices consumption through a banded tariff, and
reconciles the supplier bill against what was metered before the
cost is allocated to cost centres. Peak demand events, renewable
certificates and a carbon ledger sit alongside. Energy is integer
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
)
