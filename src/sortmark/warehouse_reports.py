"""Warehouse read models: utilisation, inventory, holds, slots.

Status-filtered reads push the status into SQL, totals aggregate
with SQL ``GROUP BY``/``SUM``/``COUNT`` over bound parameters,
and per-row listings select only the columns they print. Reports
never mutate records and never cap a read, so a busy yard cannot
silently lose rows.
"""

from datetime import date

from sortmark.money import ratio_bp, share_bp
from sortmark.records import row_int, rows_by_status
from sortmark.store import Record, Records, Registry, Store
from sortmark.validation import require_date
from sortmark.warehouse import bay_free_kg, bay_utilisation_bp, slot_end_minute


def bay_utilisation(store: Store, registry: Registry) -> Records:
    """Every bay with capacity, balance, free space and fill share."""
    bays = store.query(
        "SELECT id, code, label, facility_id, status, capacity_kg, current_kg FROM storage_bays"
    )
    rows: Records = []
    for bay in bays:
        capacity = row_int(bay, "capacity_kg")
        current = row_int(bay, "current_kg")
        rows.append(
            {
                "bay_id": row_int(bay, "id"),
                "code": str(bay["code"]),
                "label": str(bay["label"]),
                "facility_id": row_int(bay, "facility_id"),
                "status": str(bay["status"]),
                "capacity_kg": capacity,
                "current_kg": current,
                "free_kg": bay_free_kg(capacity, current) if capacity else 0,
                "utilisation_bp": bay_utilisation_bp(capacity, current) if capacity else 0,
            }
        )
    rows.sort(key=lambda row: (-int(str(row["utilisation_bp"])), str(row["code"])))
    return rows


def yard_totals(store: Store, registry: Registry) -> Record:
    """Yard-wide capacity, balance and fill share across all bays.

    Aggregated in SQL, per the contributing rule: reports do not
    load whole tables into Python to count them.
    """
    row = store.query_one(
        "SELECT COUNT(*) AS bays, COALESCE(SUM(capacity_kg), 0) AS capacity_kg, "
        "COALESCE(SUM(current_kg), 0) AS current_kg FROM storage_bays"
    )
    totals = row or {"bays": 0, "capacity_kg": 0, "current_kg": 0}
    capacity = row_int(totals, "capacity_kg")
    current = row_int(totals, "current_kg")
    return {
        "bays": row_int(totals, "bays"),
        "capacity_kg": capacity,
        "current_kg": current,
        "free_kg": capacity - current,
        "utilisation_bp": ratio_bp(current, capacity) if capacity else 0,
    }


def stockpile_inventory(store: Store, registry: Registry) -> Records:
    """Estimated kilograms by material across live stockpiles, in SQL."""
    return store.query(
        "SELECT material_id, COUNT(*) AS stockpiles, "
        "COALESCE(SUM(estimated_kg), 0) AS estimated_kg, "
        "COALESCE(SUM(volume_m3_x10), 0) AS volume_m3_x10 "
        "FROM stockpiles WHERE status NOT IN ('depleted', 'closed') "
        "GROUP BY material_id ORDER BY material_id"
    )


def count_variance_summary(store: Store, registry: Registry) -> Records:
    """Reconciled counts with signed variance in kg and cents."""
    rows: Records = []
    for count in rows_by_status(store, registry, "inventory-count", ("reconciled",)):
        book = row_int(count, "book_kg")
        variance = row_int(count, "variance_kg")
        rows.append(
            {
                "count_id": row_int(count, "id"),
                "code": str(count["code"]),
                "facility_id": row_int(count, "facility_id"),
                "counted_on": str(count["counted_on"]),
                "book_kg": book,
                "counted_kg": row_int(count, "counted_kg"),
                "variance_kg": variance,
                "variance_bp": share_bp(variance, book),
                "variance_cents": row_int(count, "variance_cents"),
            }
        )
    rows.sort(key=lambda row: (str(row["counted_on"]), str(row["code"])))
    return rows


def quarantine_ageing(store: Store, registry: Registry, *, as_of: str) -> Records:
    """Held quarantine stock with days held, oldest first."""
    require_date("as_of", as_of)
    as_of_date = date.fromisoformat(as_of)
    rows: Records = []
    for hold in rows_by_status(store, registry, "quarantine-hold", ("held",)):
        held_days = (as_of_date - date.fromisoformat(str(hold["held_on"]))).days
        rows.append(
            {
                "hold_id": row_int(hold, "id"),
                "code": str(hold["code"]),
                "facility_id": row_int(hold, "facility_id"),
                "reason": str(hold["reason"]),
                "held_on": str(hold["held_on"]),
                "held_days": held_days,
                "quantity_kg": row_int(hold, "quantity_kg"),
            }
        )
    rows.sort(key=lambda row: (-int(str(row["held_days"])), str(row["code"])))
    return rows


def slot_schedule(store: Store, registry: Registry, *, slot_on: str) -> Records:
    """Loading slots for one day with end minute and free capacity."""
    require_date("slot_on", slot_on)
    slots = store.query(
        "SELECT id, code, bay_id, party_id, start_minute, duration_minutes, "
        "capacity_kg, booked_kg, status FROM loading_slots WHERE slot_on = ?",
        (slot_on,),
    )
    rows: Records = []
    for slot in slots:
        capacity = row_int(slot, "capacity_kg")
        booked = row_int(slot, "booked_kg")
        rows.append(
            {
                "slot_id": row_int(slot, "id"),
                "code": str(slot["code"]),
                "bay_id": row_int(slot, "bay_id"),
                "party_id": row_int(slot, "party_id"),
                "start_minute": row_int(slot, "start_minute"),
                "end_minute": slot_end_minute(
                    row_int(slot, "start_minute"), row_int(slot, "duration_minutes")
                ),
                "capacity_kg": capacity,
                "booked_kg": booked,
                "free_kg": capacity - booked,
                "status": str(slot["status"]),
            }
        )
    rows.sort(key=lambda row: (int(str(row["start_minute"])), str(row["code"])))
    return rows


def movement_totals(store: Store, registry: Registry, *, since: str, until: str) -> Record:
    """Recorded and verified movement kilograms inside a date range."""
    require_date("since", since)
    require_date("until", until)
    row = store.query_one(
        "SELECT COUNT(*) AS movements, "
        "COALESCE(SUM(CASE WHEN from_bay_id IS NULL THEN quantity_kg ELSE 0 END), 0) "
        "AS in_kg, "
        "COALESCE(SUM(CASE WHEN from_bay_id IS NOT NULL AND to_bay_id IS NULL "
        "THEN quantity_kg ELSE 0 END), 0) AS out_kg, "
        "COALESCE(SUM(CASE WHEN from_bay_id IS NOT NULL AND to_bay_id IS NOT NULL "
        "THEN quantity_kg ELSE 0 END), 0) AS between_kg "
        "FROM bay_movements WHERE status != 'void' "
        "AND moved_on >= ? AND moved_on <= ?",
        (since, until),
    )
    totals = row or {"movements": 0, "in_kg": 0, "out_kg": 0, "between_kg": 0}
    return {
        "since": since,
        "until": until,
        "movements": row_int(totals, "movements"),
        "in_kg": row_int(totals, "in_kg"),
        "out_kg": row_int(totals, "out_kg"),
        "between_kg": row_int(totals, "between_kg"),
    }


def warehouse_report(store: Store, registry: Registry, *, as_of: str) -> Record:
    """Bundled warehouse report for one as-of date."""
    require_date("as_of", as_of)
    return {
        "as_of": as_of,
        "yard": yard_totals(store, registry),
        "bays": bay_utilisation(store, registry),
        "stockpiles": stockpile_inventory(store, registry),
        "counts": count_variance_summary(store, registry),
        "quarantine": quarantine_ageing(store, registry, as_of=as_of),
        "slots": slot_schedule(store, registry, slot_on=as_of),
    }
