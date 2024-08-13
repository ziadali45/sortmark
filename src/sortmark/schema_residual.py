"""Residual disposal schema: streams, contractors, landfill cells.

Migration versions are global and append-only; residual disposal
and landfill diversion own 72 to 74. Weights are integer
kilograms, money integer cents, shares integer basis points,
matching the entity specs.
"""

from __future__ import annotations

from sortmark.store import (
    ACTIVE_STATUS,
    CODE_COLUMN,
    FACILITY_ID_COLUMN,
    ID_COLUMN,
    Migration,
)

RESIDUAL_MIGRATIONS: tuple[Migration, ...] = (
    (
        72,
        [
            "CREATE TABLE residual_streams ("
            + ID_COLUMN
            + CODE_COLUMN
            + FACILITY_ID_COLUMN
            + "label TEXT NOT NULL, "
            "kind TEXT NOT NULL DEFAULT 'mixed_residual', "
            "expected_kg_per_day INTEGER NOT NULL DEFAULT 0, "
            "contamination_limit_bp INTEGER NOT NULL DEFAULT 1000, "
            "divertible_bp INTEGER NOT NULL DEFAULT 0, " + ACTIVE_STATUS,
            "CREATE TABLE disposal_contractors ("
            + ID_COLUMN
            + CODE_COLUMN
            + FACILITY_ID_COLUMN
            + "label TEXT NOT NULL, "
            "permit_no TEXT NOT NULL, "
            "gate_fee_cents_per_tonne INTEGER NOT NULL DEFAULT 0, "
            "haul_cents_per_tonne INTEGER NOT NULL DEFAULT 0, "
            "tax_cents_per_tonne INTEGER NOT NULL DEFAULT 0, "
            "status TEXT NOT NULL DEFAULT 'active')",
            "CREATE TABLE landfill_cells ("
            + ID_COLUMN
            + CODE_COLUMN
            + FACILITY_ID_COLUMN
            + "contractor_id INTEGER REFERENCES disposal_contractors(id), "
            "label TEXT NOT NULL, "
            "capacity_kg INTEGER NOT NULL DEFAULT 1000000, "
            "filled_kg INTEGER NOT NULL DEFAULT 0, "
            "opened_on TEXT NOT NULL, "
            "status TEXT NOT NULL DEFAULT 'open')",
            "CREATE INDEX idx_residual_streams_facility ON residual_streams (facility_id, status)",
            "CREATE INDEX idx_disposal_contractors_facility "
            "ON disposal_contractors (facility_id, status)",
            "CREATE INDEX idx_landfill_cells_facility ON landfill_cells (facility_id, status)",
        ],
    ),
)
