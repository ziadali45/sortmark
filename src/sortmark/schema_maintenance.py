"""Maintenance schema: schedules, spares, downtime.

Versions 15 to 17. Version 15 adds preventive-maintenance
schedules and extends the existing work_orders table (migration 6)
with assignment, due date and integer-cent labour/parts costing, so
a work order carries its full cost without a side table. Minutes,
quantities and cents are integers throughout; dates are ISO text,
matching the rest of the schema.
"""

from __future__ import annotations

from sortmark.store import (
    ACTIVE_STATUS,
    CODE_COLUMN,
    FACILITY_ID_COLUMN,
    ID_COLUMN,
    ISSUED_ON_COLUMN,
    ISSUED_STATUS,
    NAME_COLUMN,
    RECORDED_STATUS,
    TITLE_COLUMN,
    UNIT_COST_CENTS_COLUMN,
    Migration,
)

MAINTENANCE_MIGRATIONS: tuple[Migration, ...] = (
    (
        15,
        [
            "CREATE TABLE maintenance_schedules ("
            + ID_COLUMN
            + CODE_COLUMN
            + "equipment_id INTEGER NOT NULL REFERENCES equipment(id), "
            + TITLE_COLUMN
            + "kind TEXT NOT NULL DEFAULT 'inspection', "
            "interval_days INTEGER NOT NULL DEFAULT 90, "
            "lead_days INTEGER NOT NULL DEFAULT 7, "
            "last_done_on TEXT NOT NULL DEFAULT '', "
            "next_due_on TEXT NOT NULL, "
            "estimated_minutes INTEGER NOT NULL DEFAULT 0, "
            "assigned_user_id INTEGER REFERENCES users(id), " + ACTIVE_STATUS,
            "CREATE INDEX idx_maintenance_schedules_due "
            "ON maintenance_schedules (status, next_due_on)",
            "CREATE INDEX idx_maintenance_schedules_equipment "
            "ON maintenance_schedules (equipment_id, status)",
            "ALTER TABLE work_orders ADD COLUMN kind TEXT NOT NULL DEFAULT 'corrective'",
            "ALTER TABLE work_orders ADD COLUMN assigned_user_id INTEGER REFERENCES users(id)",
            "ALTER TABLE work_orders ADD COLUMN schedule_id "
            "INTEGER REFERENCES maintenance_schedules(id)",
            "ALTER TABLE work_orders ADD COLUMN due_on TEXT NOT NULL DEFAULT ''",
            "ALTER TABLE work_orders ADD COLUMN estimated_minutes INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE work_orders ADD COLUMN labour_minutes INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE work_orders ADD COLUMN labour_rate_cents_per_hour "
            "INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE work_orders ADD COLUMN labour_cost_cents INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE work_orders ADD COLUMN parts_cost_cents INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE work_orders ADD COLUMN total_cost_cents INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE work_orders ADD COLUMN downtime_minutes INTEGER NOT NULL DEFAULT 0",
            "CREATE INDEX idx_work_orders_equipment ON work_orders (equipment_id, status)",
            "CREATE INDEX idx_work_orders_due ON work_orders (status, due_on)",
            "CREATE INDEX idx_work_orders_schedule ON work_orders (schedule_id, status)",
        ],
    ),
    (
        16,
        [
            "CREATE TABLE spare_parts ("
            + ID_COLUMN
            + CODE_COLUMN
            + FACILITY_ID_COLUMN
            + NAME_COLUMN
            + "category TEXT NOT NULL DEFAULT 'other', "
            "unit TEXT NOT NULL DEFAULT 'each', "
            "stock_qty INTEGER NOT NULL DEFAULT 0, "
            "reorder_point INTEGER NOT NULL DEFAULT 0, "
            "reorder_qty INTEGER NOT NULL DEFAULT 0, "
            + UNIT_COST_CENTS_COLUMN
            + "supplier_id INTEGER REFERENCES parties(id), "
            "bin_location TEXT NOT NULL DEFAULT '', "
            "lead_time_days INTEGER NOT NULL DEFAULT 0, " + ACTIVE_STATUS,
            "CREATE INDEX idx_spare_parts_facility ON spare_parts (facility_id, status)",
            "CREATE INDEX idx_spare_parts_reorder ON spare_parts (status, stock_qty)",
            "CREATE TABLE work_order_parts ("
            + ID_COLUMN
            + CODE_COLUMN
            + "work_order_id INTEGER NOT NULL REFERENCES work_orders(id), "
            "spare_part_id INTEGER NOT NULL REFERENCES spare_parts(id), "
            "qty INTEGER NOT NULL, "
            "returned_qty INTEGER NOT NULL DEFAULT 0, "
            + UNIT_COST_CENTS_COLUMN
            + "line_cost_cents INTEGER NOT NULL DEFAULT 0, "
            + ISSUED_ON_COLUMN
            + "returned_on TEXT NOT NULL DEFAULT '', "
            + ISSUED_STATUS,
            "CREATE INDEX idx_work_order_parts_order ON work_order_parts (work_order_id, status)",
            "CREATE INDEX idx_work_order_parts_part ON work_order_parts (spare_part_id, issued_on)",
        ],
    ),
    (
        17,
        [
            "CREATE TABLE spare_movements ("
            + ID_COLUMN
            + CODE_COLUMN
            + "spare_part_id INTEGER NOT NULL REFERENCES spare_parts(id), "
            "work_order_id INTEGER REFERENCES work_orders(id), "
            "kind TEXT NOT NULL, "
            "qty_delta INTEGER NOT NULL, "
            "balance_after INTEGER NOT NULL DEFAULT 0, "
            + UNIT_COST_CENTS_COLUMN
            + "value_cents INTEGER NOT NULL DEFAULT 0, "
            "reference TEXT NOT NULL DEFAULT '', "
            "occurred_on TEXT NOT NULL, " + RECORDED_STATUS,
            "CREATE INDEX idx_spare_movements_part ON spare_movements (spare_part_id, occurred_on)",
            "CREATE INDEX idx_spare_movements_kind ON spare_movements (kind, occurred_on)",
            "CREATE TABLE downtime_events ("
            + ID_COLUMN
            + CODE_COLUMN
            + "equipment_id INTEGER NOT NULL REFERENCES equipment(id), "
            "work_order_id INTEGER REFERENCES work_orders(id), "
            "kind TEXT NOT NULL DEFAULT 'unplanned', "
            "cause TEXT NOT NULL DEFAULT 'other', "
            "occurred_on TEXT NOT NULL, "
            "start_minute INTEGER NOT NULL DEFAULT 0, "
            "duration_minutes INTEGER NOT NULL DEFAULT 0, "
            "planned_minutes INTEGER NOT NULL DEFAULT 0, "
            "lost_kg INTEGER NOT NULL DEFAULT 0, " + RECORDED_STATUS,
            "CREATE INDEX idx_downtime_events_equipment "
            "ON downtime_events (equipment_id, occurred_on)",
            "CREATE INDEX idx_downtime_events_kind ON downtime_events (kind, occurred_on)",
        ],
    ),
)
