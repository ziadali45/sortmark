"""Water management schema: sources, tanks, runs, leaks, targets.

Migration versions are global and append-only; water management
owns 66 to 68. Volumes are integer litres, pH and turbidity
tenths, matching the entity specs.
"""

from __future__ import annotations

from sortmark.store import (
    ACTIVE_STATUS,
    CODE_COLUMN,
    FACILITY_ID_COLUMN,
    ID_COLUMN,
    PERIOD_START_COLUMN,
    RECORDED_STATUS,
    Migration,
)

WATER_MIGRATIONS: tuple[Migration, ...] = (
    (
        66,
        [
            "CREATE TABLE water_sources ("
            + ID_COLUMN
            + CODE_COLUMN
            + FACILITY_ID_COLUMN
            + "label TEXT NOT NULL, "
            "kind TEXT NOT NULL DEFAULT 'mains', "
            "daily_limit_litres INTEGER NOT NULL DEFAULT 0, "
            "cost_cents_per_kilolitre INTEGER NOT NULL DEFAULT 0, " + ACTIVE_STATUS,
            "CREATE TABLE water_tanks ("
            + ID_COLUMN
            + CODE_COLUMN
            + FACILITY_ID_COLUMN
            + "source_id INTEGER REFERENCES water_sources(id), "
            "label TEXT NOT NULL, "
            "capacity_litres INTEGER NOT NULL DEFAULT 10000, "
            "current_litres INTEGER NOT NULL DEFAULT 0, "
            "low_level_litres INTEGER NOT NULL DEFAULT 1000, "
            "cleaned_on TEXT NOT NULL, "
            "status TEXT NOT NULL DEFAULT 'in_service')",
            "CREATE TABLE tank_readings ("
            + ID_COLUMN
            + CODE_COLUMN
            + "tank_id INTEGER NOT NULL REFERENCES water_tanks(id), "
            "read_on TEXT NOT NULL, "
            "reader TEXT NOT NULL, "
            "level_litres INTEGER NOT NULL DEFAULT 0, " + RECORDED_STATUS,
            "CREATE INDEX idx_water_sources_facility ON water_sources (facility_id, status)",
            "CREATE INDEX idx_water_tanks_facility ON water_tanks (facility_id, status)",
            "CREATE INDEX idx_tank_readings_tank ON tank_readings (tank_id, read_on)",
        ],
    ),
    (
        67,
        [
            "CREATE TABLE dust_suppression_runs ("
            + ID_COLUMN
            + CODE_COLUMN
            + FACILITY_ID_COLUMN
            + "tank_id INTEGER REFERENCES water_tanks(id), "
            "area TEXT NOT NULL, "
            "run_on TEXT NOT NULL, "
            "operator TEXT NOT NULL, "
            "duration_minutes INTEGER NOT NULL DEFAULT 0, "
            "litres_used INTEGER NOT NULL DEFAULT 0, " + RECORDED_STATUS,
            "CREATE TABLE washdown_events ("
            + ID_COLUMN
            + CODE_COLUMN
            + FACILITY_ID_COLUMN
            + "tank_id INTEGER REFERENCES water_tanks(id), "
            "area TEXT NOT NULL, "
            "washed_on TEXT NOT NULL, "
            "operator TEXT NOT NULL, "
            "litres_used INTEGER NOT NULL DEFAULT 0, "
            "detergent_ml INTEGER NOT NULL DEFAULT 0, " + RECORDED_STATUS,
            "CREATE TABLE water_quality_tests ("
            + ID_COLUMN
            + CODE_COLUMN
            + FACILITY_ID_COLUMN
            + "source_id INTEGER REFERENCES water_sources(id), "
            "tank_id INTEGER REFERENCES water_tanks(id), "
            "tested_on TEXT NOT NULL, "
            "tester TEXT NOT NULL, "
            "ph_x10 INTEGER NOT NULL DEFAULT 70, "
            "turbidity_ntu_x10 INTEGER NOT NULL DEFAULT 0, "
            "conductivity_us_cm INTEGER NOT NULL DEFAULT 0, " + RECORDED_STATUS,
            "CREATE INDEX idx_dust_runs_facility ON dust_suppression_runs (facility_id, run_on)",
            "CREATE INDEX idx_washdown_facility ON washdown_events (facility_id, washed_on)",
            "CREATE INDEX idx_water_quality_facility "
            "ON water_quality_tests (facility_id, tested_on)",
        ],
    ),
    (
        68,
        [
            "CREATE TABLE leak_reports ("
            + ID_COLUMN
            + CODE_COLUMN
            + FACILITY_ID_COLUMN
            + "tank_id INTEGER REFERENCES water_tanks(id), "
            "location TEXT NOT NULL, "
            "reported_on TEXT NOT NULL, "
            "severity TEXT NOT NULL DEFAULT 'minor', "
            "loss_litres_per_day INTEGER NOT NULL DEFAULT 0, "
            "repaired_on TEXT NOT NULL DEFAULT '', "
            "status TEXT NOT NULL DEFAULT 'reported')",
            "CREATE TABLE water_targets ("
            + ID_COLUMN
            + CODE_COLUMN
            + FACILITY_ID_COLUMN
            + PERIOD_START_COLUMN
            + "period_days INTEGER NOT NULL DEFAULT 30, "
            "target_litres INTEGER NOT NULL DEFAULT 0, "
            "actual_litres INTEGER NOT NULL DEFAULT 0, " + ACTIVE_STATUS,
            "CREATE INDEX idx_leak_reports_facility ON leak_reports (facility_id, status)",
            "CREATE INDEX idx_water_targets_facility ON water_targets (facility_id, period_start)",
        ],
    ),
)
