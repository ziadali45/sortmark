"""Maintenance schema: schedules, spares, downtime.

Versions 15 to 17. Version 15 adds preventive-maintenance
schedules and extends the existing work_orders table (migration 6)
with assignment, due date and integer-cent labour/parts costing, so
a work order carries its full cost without a side table. Minutes,
quantities and cents are integers throughout; dates are ISO text,
matching the rest of the schema.
"""

from __future__ import annotations

from sortmark.store import Migration

MAINTENANCE_MIGRATIONS: tuple[Migration, ...] = (
    (
        15,
        [
            "CREATE TABLE maintenance_schedules ("
            "id INTEGER PRIMARY KEY, "
            "code TEXT NOT NULL UNIQUE, "
            "equipment_id INTEGER NOT NULL REFERENCES equipment(id), "
            "title TEXT NOT NULL, "
            "kind TEXT NOT NULL DEFAULT 'inspection', "
            "interval_days INTEGER NOT NULL DEFAULT 90, "
            "lead_days INTEGER NOT NULL DEFAULT 7, "
            "last_done_on TEXT NOT NULL DEFAULT '', "
            "next_due_on TEXT NOT NULL, "
            "estimated_minutes INTEGER NOT NULL DEFAULT 0, "
            "assigned_user_id INTEGER REFERENCES users(id), "
            "status TEXT NOT NULL DEFAULT 'active')",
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
)
