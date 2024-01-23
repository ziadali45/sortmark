"""Fleet schema: fuel tanks and issues, inspections, tyres, services.

Migration versions are global and append-only; fleet owns 48 to
50. Volumes are whole litres, distances whole kilometres, tread
tenths of a millimetre and money integer cents, so tank balances
and consumption reproduce exactly from the stored rows. Vehicle
links are real foreign keys to the gate vehicle register.
"""

from __future__ import annotations

from sortmark.store import CODE_COLUMN, FACILITY_ID_COLUMN, ID_COLUMN, Migration

FLEET_MIGRATIONS: tuple[Migration, ...] = (
    (
        48,
        [
            "CREATE TABLE fuel_tanks ("
            + ID_COLUMN
            + CODE_COLUMN
            + FACILITY_ID_COLUMN
            + "fuel_kind TEXT NOT NULL DEFAULT 'diesel', "
            "capacity_litres INTEGER NOT NULL DEFAULT 1000, "
            "level_litres INTEGER NOT NULL DEFAULT 0, "
            "reorder_litres INTEGER NOT NULL DEFAULT 0, "
            "last_cost_cents_per_litre INTEGER NOT NULL DEFAULT 0, "
            "status TEXT NOT NULL DEFAULT 'active')",
            "CREATE TABLE fuel_deliveries ("
            + ID_COLUMN
            + CODE_COLUMN
            + "tank_id INTEGER NOT NULL REFERENCES fuel_tanks(id), "
            "party_id INTEGER REFERENCES parties(id), "
            "delivered_on TEXT NOT NULL, "
            "litres INTEGER NOT NULL DEFAULT 1, "
            "unit_cost_cents INTEGER NOT NULL DEFAULT 0, "
            "total_cents INTEGER NOT NULL DEFAULT 0, "
            "delivery_ref TEXT NOT NULL DEFAULT '', "
            "status TEXT NOT NULL DEFAULT 'scheduled')",
            "CREATE TABLE fuel_issues ("
            + ID_COLUMN
            + CODE_COLUMN
            + "tank_id INTEGER NOT NULL REFERENCES fuel_tanks(id), "
            "vehicle_id INTEGER NOT NULL REFERENCES vehicles(id), "
            "issued_on TEXT NOT NULL, "
            "litres INTEGER NOT NULL DEFAULT 1, "
            "odometer_km INTEGER NOT NULL DEFAULT 0, "
            "driver_name TEXT NOT NULL, "
            "cost_cents INTEGER NOT NULL DEFAULT 0, "
            "status TEXT NOT NULL DEFAULT 'recorded')",
            "CREATE INDEX idx_fuel_tanks_facility ON fuel_tanks (facility_id, status)",
            "CREATE INDEX idx_fuel_deliveries_tank ON fuel_deliveries (tank_id, status)",
            "CREATE INDEX idx_fuel_issues_vehicle ON fuel_issues (vehicle_id, issued_on)",
            "CREATE INDEX idx_fuel_issues_tank ON fuel_issues (tank_id, issued_on)",
        ],
    ),
    (
        49,
        [
            "CREATE TABLE odometer_readings ("
            + ID_COLUMN
            + CODE_COLUMN
            + "vehicle_id INTEGER NOT NULL REFERENCES vehicles(id), "
            "read_on TEXT NOT NULL, "
            "odometer_km INTEGER NOT NULL DEFAULT 0, "
            "source TEXT NOT NULL DEFAULT 'manual', "
            "status TEXT NOT NULL DEFAULT 'recorded')",
            "CREATE TABLE vehicle_inspections ("
            + ID_COLUMN
            + CODE_COLUMN
            + "vehicle_id INTEGER NOT NULL REFERENCES vehicles(id), "
            + FACILITY_ID_COLUMN
            + "inspected_on TEXT NOT NULL, "
            "inspector TEXT NOT NULL, "
            "checks_total INTEGER NOT NULL DEFAULT 0, "
            "checks_passed INTEGER NOT NULL DEFAULT 0, "
            "defects INTEGER NOT NULL DEFAULT 0, "
            "score_bp INTEGER NOT NULL DEFAULT 0, "
            "status TEXT NOT NULL DEFAULT 'planned')",
            "CREATE TABLE tyre_records ("
            + ID_COLUMN
            + CODE_COLUMN
            + "vehicle_id INTEGER NOT NULL REFERENCES vehicles(id), "
            "position TEXT NOT NULL DEFAULT 'front_left', "
            "fitted_on TEXT NOT NULL, "
            "fitted_odometer_km INTEGER NOT NULL DEFAULT 0, "
            "tread_mm_x10 INTEGER NOT NULL DEFAULT 80, "
            "new_tread_mm_x10 INTEGER NOT NULL DEFAULT 80, "
            "cost_cents INTEGER NOT NULL DEFAULT 0, "
            "status TEXT NOT NULL DEFAULT 'fitted')",
            "CREATE INDEX idx_odometer_vehicle ON odometer_readings (vehicle_id, read_on)",
            "CREATE INDEX idx_vehicle_inspections_vehicle "
            "ON vehicle_inspections (vehicle_id, inspected_on)",
            "CREATE INDEX idx_tyre_records_vehicle ON tyre_records (vehicle_id, status)",
        ],
    ),
    (
        50,
        [
            "CREATE TABLE fleet_services ("
            + ID_COLUMN
            + CODE_COLUMN
            + "vehicle_id INTEGER NOT NULL REFERENCES vehicles(id), "
            "kind TEXT NOT NULL DEFAULT 'minor', "
            "due_on TEXT NOT NULL, "
            "due_odometer_km INTEGER NOT NULL DEFAULT 0, "
            "completed_on TEXT NOT NULL DEFAULT '', "
            "completed_odometer_km INTEGER NOT NULL DEFAULT 0, "
            "cost_cents INTEGER NOT NULL DEFAULT 0, "
            "status TEXT NOT NULL DEFAULT 'scheduled')",
            "CREATE TABLE driver_checks ("
            + ID_COLUMN
            + CODE_COLUMN
            + FACILITY_ID_COLUMN
            + "driver_name TEXT NOT NULL, "
            "licence_ref TEXT NOT NULL, "
            "checked_on TEXT NOT NULL, "
            "licence_expires_on TEXT NOT NULL, "
            "penalty_points INTEGER NOT NULL DEFAULT 0, "
            "status TEXT NOT NULL DEFAULT 'valid')",
            "CREATE INDEX idx_fleet_services_vehicle ON fleet_services (vehicle_id, status)",
            "CREATE INDEX idx_fleet_services_due ON fleet_services (status, due_on)",
            "CREATE INDEX idx_driver_checks_expiry ON driver_checks (status, licence_expires_on)",
        ],
    ),
)
