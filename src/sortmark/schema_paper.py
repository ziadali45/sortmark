"""Paper and cardboard schema: grades, bales, pulping, shipments.

Migration versions are global and append-only; paper and
cardboard recycling owns 90 to 92. Weights are integer grams so
moisture correction stays exact from a laboratory sample to a
full bale, money is integer cents and shares are integer basis
points, matching the entity specs.
"""

from __future__ import annotations

from sortmark.store import (
    ACTIVE_STATUS,
    CODE_COLUMN,
    FACILITY_ID_COLUMN,
    ID_COLUMN,
    Migration,
)

PAPER_MIGRATIONS: tuple[Migration, ...] = (
    (
        90,
        [
            "CREATE TABLE paper_grades ("
            + ID_COLUMN
            + CODE_COLUMN
            + FACILITY_ID_COLUMN
            + "label TEXT NOT NULL, "
            "family TEXT NOT NULL DEFAULT 'mixed', "
            "moisture_limit_bp INTEGER NOT NULL DEFAULT 1200, "
            "target_moisture_bp INTEGER NOT NULL DEFAULT 1000, "
            "prohibitives_limit_bp INTEGER NOT NULL DEFAULT 100, "
            "outthrow_limit_bp INTEGER NOT NULL DEFAULT 300, "
            "base_price_cents_per_tonne INTEGER NOT NULL DEFAULT 0, " + ACTIVE_STATUS,
            "CREATE TABLE paper_bales ("
            + ID_COLUMN
            + CODE_COLUMN
            + FACILITY_ID_COLUMN
            + "grade_id INTEGER NOT NULL REFERENCES paper_grades(id), "
            "supplier TEXT NOT NULL, "
            "received_on TEXT NOT NULL, "
            "gross_g INTEGER NOT NULL DEFAULT 0, "
            "tare_g INTEGER NOT NULL DEFAULT 0, "
            "net_g INTEGER NOT NULL DEFAULT 0, "
            "dry_g INTEGER NOT NULL DEFAULT 0, "
            "moisture_bp INTEGER NOT NULL DEFAULT 0, "
            "prohibitives_bp INTEGER NOT NULL DEFAULT 0, "
            "outthrow_bp INTEGER NOT NULL DEFAULT 0, "
            "status TEXT NOT NULL DEFAULT 'received')",
            "CREATE INDEX idx_paper_grades_facility ON paper_grades (facility_id, status)",
            "CREATE INDEX idx_paper_bales_facility ON paper_bales (facility_id, received_on)",
            "CREATE INDEX idx_paper_bales_grade ON paper_bales (grade_id, status)",
        ],
    ),
)
