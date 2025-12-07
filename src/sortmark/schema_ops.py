"""Operations schema: loads, bales, shipments, equipment, incidents."""

from sortmark.store import (
    CODE_COLUMN,
    CONTAMINATION_BP_COLUMN,
    DRAFT_STATUS,
    FACILITY_ID_COLUMN,
    ID_COLUMN,
    MATERIAL_ID_COLUMN,
    NAME_COLUMN,
    OPEN_STATUS,
    PARTY_ID_COLUMN,
    PRICE_PER_TONNE_COLUMN,
    PRODUCED_ON_COLUMN,
    RECEIVED_STATUS,
    TITLE_COLUMN,
    TOTAL_CENTS_COLUMN,
    Migration,
)

OPS_MIGRATIONS: tuple[Migration, ...] = (
    (
        4,
        [
            "CREATE TABLE inbound_loads ("
            + ID_COLUMN
            + CODE_COLUMN
            + FACILITY_ID_COLUMN
            + PARTY_ID_COLUMN
            + MATERIAL_ID_COLUMN
            + "gross_kg INTEGER NOT NULL, "
            "tare_kg INTEGER NOT NULL, "
            "net_kg INTEGER NOT NULL, "
            + CONTAMINATION_BP_COLUMN
            + "arrived_on TEXT NOT NULL, "
            + RECEIVED_STATUS,
            "CREATE TABLE bales ("
            + ID_COLUMN
            + CODE_COLUMN
            + FACILITY_ID_COLUMN
            + MATERIAL_ID_COLUMN
            + "line_id INTEGER REFERENCES sorting_lines(id), "
            "weight_kg INTEGER NOT NULL, "
            + CONTAMINATION_BP_COLUMN
            + "grade TEXT NOT NULL DEFAULT 'ungraded', "
            + PRODUCED_ON_COLUMN
            + "status TEXT NOT NULL DEFAULT 'stored')",
        ],
    ),
    (
        5,
        [
            "CREATE TABLE shipments ("
            + ID_COLUMN
            + CODE_COLUMN
            + FACILITY_ID_COLUMN
            + PARTY_ID_COLUMN
            + MATERIAL_ID_COLUMN
            + "bale_count INTEGER NOT NULL DEFAULT 0, "
            "total_kg INTEGER NOT NULL DEFAULT 0, "
            + PRICE_PER_TONNE_COLUMN
            + TOTAL_CENTS_COLUMN
            + "shipped_on TEXT NOT NULL DEFAULT '', "
            + DRAFT_STATUS,
            "CREATE TABLE equipment ("
            + ID_COLUMN
            + CODE_COLUMN
            + FACILITY_ID_COLUMN
            + NAME_COLUMN
            + "kind TEXT NOT NULL, "
            "installed_on TEXT NOT NULL, "
            "service_interval_days INTEGER NOT NULL DEFAULT 90, "
            "last_service_on TEXT NOT NULL DEFAULT '', "
            "status TEXT NOT NULL DEFAULT 'operational')",
            "CREATE TABLE incidents ("
            + ID_COLUMN
            + CODE_COLUMN
            + FACILITY_ID_COLUMN
            + TITLE_COLUMN
            + "severity TEXT NOT NULL DEFAULT 'minor', "
            "reported_on TEXT NOT NULL, " + OPEN_STATUS,
        ],
    ),
)
