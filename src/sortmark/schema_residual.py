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
    (
        73,
        [
            "CREATE TABLE disposal_loads ("
            + ID_COLUMN
            + CODE_COLUMN
            + FACILITY_ID_COLUMN
            + "stream_id INTEGER NOT NULL REFERENCES residual_streams(id), "
            "contractor_id INTEGER NOT NULL REFERENCES disposal_contractors(id), "
            "cell_id INTEGER REFERENCES landfill_cells(id), "
            "dispatched_on TEXT NOT NULL, "
            "net_kg INTEGER NOT NULL DEFAULT 0, "
            "contamination_bp INTEGER NOT NULL DEFAULT 0, "
            "gate_fee_cents INTEGER NOT NULL DEFAULT 0, "
            "haul_cents INTEGER NOT NULL DEFAULT 0, "
            "tax_cents INTEGER NOT NULL DEFAULT 0, "
            "surcharge_cents INTEGER NOT NULL DEFAULT 0, "
            "total_cents INTEGER NOT NULL DEFAULT 0, "
            "status TEXT NOT NULL DEFAULT 'dispatched')",
            "CREATE TABLE diversion_credits ("
            + ID_COLUMN
            + CODE_COLUMN
            + FACILITY_ID_COLUMN
            + "stream_id INTEGER REFERENCES residual_streams(id), "
            "scheme TEXT NOT NULL, "
            "credited_on TEXT NOT NULL, "
            "diverted_kg INTEGER NOT NULL DEFAULT 0, "
            "rate_cents_per_tonne INTEGER NOT NULL DEFAULT 0, "
            "value_cents INTEGER NOT NULL DEFAULT 0, "
            "expires_on TEXT NOT NULL DEFAULT '', "
            "status TEXT NOT NULL DEFAULT 'issued')",
            "CREATE INDEX idx_disposal_loads_facility "
            "ON disposal_loads (facility_id, dispatched_on)",
            "CREATE INDEX idx_disposal_loads_cell ON disposal_loads (cell_id, status)",
            "CREATE INDEX idx_diversion_credits_facility "
            "ON diversion_credits (facility_id, status)",
        ],
    ),
)
