"""Fire prevention schema: zones, devices, alarms, watches.

Migration versions are global and append-only; fire prevention
owns 54 to 56. Temperatures are tenths of a degree Celsius,
pressures tenths of a bar or basis points of full charge, and
stock ceilings integer kilograms, matching the entity specs.
"""

from sortmark.store import (
    ACTIVE_STATUS,
    CODE_COLUMN,
    FACILITY_ID_COLUMN,
    ID_COLUMN,
    LABEL_COLUMN,
    OPTIONAL_MATERIAL_ID_COLUMN,
    RECORDED_STATUS,
    SCHEDULED_STATUS,
    Migration,
)

FIRE_MIGRATIONS: tuple[Migration, ...] = (
    (
        54,
        [
            "CREATE TABLE fire_zones ("
            + ID_COLUMN
            + CODE_COLUMN
            + FACILITY_ID_COLUMN
            + LABEL_COLUMN
            + "risk_rating TEXT NOT NULL DEFAULT 'medium', "
            "area_m2 INTEGER NOT NULL DEFAULT 100, "
            "max_stock_kg INTEGER NOT NULL DEFAULT 0, "
            "current_stock_kg INTEGER NOT NULL DEFAULT 0, " + ACTIVE_STATUS,
            "CREATE TABLE extinguishers ("
            + ID_COLUMN
            + CODE_COLUMN
            + FACILITY_ID_COLUMN
            + "zone_id INTEGER REFERENCES fire_zones(id), "
            "kind TEXT NOT NULL DEFAULT 'foam', "
            "location TEXT NOT NULL, "
            "size_kg INTEGER NOT NULL DEFAULT 9, "
            "serviced_on TEXT NOT NULL, "
            "next_service_on TEXT NOT NULL, "
            "pressure_bp INTEGER NOT NULL DEFAULT 10000, "
            "status TEXT NOT NULL DEFAULT 'in_service')",
            "CREATE TABLE fire_alarm_tests ("
            + ID_COLUMN
            + CODE_COLUMN
            + FACILITY_ID_COLUMN
            + "zone_id INTEGER REFERENCES fire_zones(id), "
            "tested_on TEXT NOT NULL, "
            "tester TEXT NOT NULL, "
            "devices_tested INTEGER NOT NULL DEFAULT 0, "
            "devices_failed INTEGER NOT NULL DEFAULT 0, " + RECORDED_STATUS,
            "CREATE INDEX idx_fire_zones_facility ON fire_zones (facility_id, status)",
            "CREATE INDEX idx_extinguishers_due ON extinguishers (next_service_on, status)",
            "CREATE INDEX idx_fire_alarm_tests_zone ON fire_alarm_tests (zone_id, tested_on)",
        ],
    ),
    (
        55,
        [
            "CREATE TABLE hydrant_checks ("
            + ID_COLUMN
            + CODE_COLUMN
            + FACILITY_ID_COLUMN
            + "location TEXT NOT NULL, "
            "checked_on TEXT NOT NULL, "
            "checker TEXT NOT NULL, "
            "flow_litres_per_minute INTEGER NOT NULL DEFAULT 0, "
            "pressure_bar_x10 INTEGER NOT NULL DEFAULT 0, " + RECORDED_STATUS,
            "CREATE TABLE thermal_cameras ("
            + ID_COLUMN
            + CODE_COLUMN
            + FACILITY_ID_COLUMN
            + "zone_id INTEGER NOT NULL REFERENCES fire_zones(id), "
            + LABEL_COLUMN
            + "installed_on TEXT NOT NULL, "
            "threshold_celsius_x10 INTEGER NOT NULL DEFAULT 700, " + ACTIVE_STATUS,
            "CREATE TABLE thermal_alarms ("
            + ID_COLUMN
            + CODE_COLUMN
            + "camera_id INTEGER NOT NULL REFERENCES thermal_cameras(id), "
            "raised_on TEXT NOT NULL, "
            "peak_celsius_x10 INTEGER NOT NULL DEFAULT 0, "
            "acknowledged_by TEXT NOT NULL DEFAULT '', "
            "cleared_on TEXT NOT NULL DEFAULT '', "
            "status TEXT NOT NULL DEFAULT 'raised')",
            "CREATE INDEX idx_hydrant_checks_facility ON hydrant_checks (facility_id, checked_on)",
            "CREATE INDEX idx_thermal_cameras_zone ON thermal_cameras (zone_id, status)",
            "CREATE INDEX idx_thermal_alarms_camera ON thermal_alarms (camera_id, status)",
        ],
    ),
    (
        56,
        [
            "CREATE TABLE hot_load_events ("
            + ID_COLUMN
            + CODE_COLUMN
            + FACILITY_ID_COLUMN
            + "zone_id INTEGER REFERENCES fire_zones(id), "
            + OPTIONAL_MATERIAL_ID_COLUMN
            + "detected_on TEXT NOT NULL, "
            "temperature_celsius_x10 INTEGER NOT NULL DEFAULT 0, "
            "action TEXT NOT NULL DEFAULT 'cooled', "
            "quantity_kg INTEGER NOT NULL DEFAULT 0, "
            "status TEXT NOT NULL DEFAULT 'detected')",
            "CREATE TABLE fire_watches ("
            + ID_COLUMN
            + CODE_COLUMN
            + FACILITY_ID_COLUMN
            + "zone_id INTEGER NOT NULL REFERENCES fire_zones(id), "
            "watch_on TEXT NOT NULL, "
            "watcher TEXT NOT NULL, "
            "start_minute INTEGER NOT NULL, "
            "duration_minutes INTEGER NOT NULL DEFAULT 480, "
            "checks_required INTEGER NOT NULL DEFAULT 0, "
            "checks_completed INTEGER NOT NULL DEFAULT 0, " + SCHEDULED_STATUS,
            "CREATE INDEX idx_hot_load_events_facility ON hot_load_events (facility_id, status)",
            "CREATE INDEX idx_fire_watches_day ON fire_watches (watch_on, status)",
        ],
    ),
)
