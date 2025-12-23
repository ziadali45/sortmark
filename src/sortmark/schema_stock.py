"""Stock movements, line runs and supply contracts schema."""

from sortmark.store import (
    CODE_COLUMN,
    DRAFT_STATUS,
    ENDS_ON_COLUMN,
    FACILITY_ID_COLUMN,
    ID_COLUMN,
    INPUT_KG_COLUMN,
    MATERIAL_ID_COLUMN,
    PARTY_ID_COLUMN,
    PLANNED_STATUS,
    PRICE_PER_TONNE_COLUMN,
    STARTS_ON_COLUMN,
    Migration,
)

STOCK_MIGRATIONS: tuple[Migration, ...] = (
    (
        7,
        [
            "CREATE TABLE stock_movements ("
            + ID_COLUMN
            + CODE_COLUMN
            + FACILITY_ID_COLUMN
            + MATERIAL_ID_COLUMN
            + "kind TEXT NOT NULL, "
            "kg INTEGER NOT NULL, "
            "moved_on TEXT NOT NULL, "
            "note TEXT NOT NULL DEFAULT '')",
            "CREATE TABLE line_runs ("
            + ID_COLUMN
            + CODE_COLUMN
            + "line_id INTEGER NOT NULL REFERENCES sorting_lines(id), "
            "shift_date TEXT NOT NULL, "
            + INPUT_KG_COLUMN
            + "output_kg INTEGER NOT NULL DEFAULT 0, "
            "residue_kg INTEGER NOT NULL DEFAULT 0, "
            "downtime_minutes INTEGER NOT NULL DEFAULT 0, " + PLANNED_STATUS,
            "CREATE TABLE contracts ("
            + ID_COLUMN
            + CODE_COLUMN
            + PARTY_ID_COLUMN
            + MATERIAL_ID_COLUMN
            + PRICE_PER_TONNE_COLUMN
            + "min_kg_per_month INTEGER NOT NULL DEFAULT 0, "
            + STARTS_ON_COLUMN
            + ENDS_ON_COLUMN
            + DRAFT_STATUS,
        ],
    ),
)
