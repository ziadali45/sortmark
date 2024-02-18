"""Warehouse read models: utilisation, inventory, holds, slots.

Status-filtered reads push the status into SQL. Reports never
mutate records and never cap a read: every helper pages through
``list_all_records`` so a busy yard cannot silently lose rows.
"""

from __future__ import annotations

from datetime import date

from sortmark.money import ratio_bp
from sortmark.records import list_all_records, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.validation import require_date
from sortmark.warehouse import bay_free_kg, bay_utilisation_bp, slot_end_minute


def _by_status(
    store: Store, registry: SpecRegistry, entity: str, status: str
) -> list[dict[str, object]]:
    return list_all_records(store, registry, entity, filters={"status": status})


def bay_utilisation(store: Store, registry: SpecRegistry) -> list[dict[str, object]]:
    """Every bay with capacity, balance, free space and fill share."""
    rows: list[dict[str, object]] = []
    for bay in list_all_records(store, registry, "storage-bay"):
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


def yard_totals(store: Store, registry: SpecRegistry) -> dict[str, object]:
    """Yard-wide capacity, balance and fill share across all bays."""
    capacity = 0
    current = 0
    bays = list_all_records(store, registry, "storage-bay")
    for bay in bays:
        capacity += row_int(bay, "capacity_kg")
        current += row_int(bay, "current_kg")
    return {
        "bays": len(bays),
        "capacity_kg": capacity,
        "current_kg": current,
        "free_kg": capacity - current,
        "utilisation_bp": ratio_bp(current, capacity) if capacity else 0,
    }


def stockpile_inventory(store: Store, registry: SpecRegistry) -> list[dict[str, object]]:
    """Estimated kilograms by material across live stockpiles."""
    totals: dict[int, dict[str, object]] = {}
    for pile in list_all_records(store, registry, "stockpile"):
        if str(pile["status"]) in ("depleted", "closed"):
            continue
        material_id = row_int(pile, "material_id")
        bucket = totals.setdefault(
            material_id,
            {"material_id": material_id, "stockpiles": 0, "estimated_kg": 0, "volume_m3_x10": 0},
        )
        bucket["stockpiles"] = int(str(bucket["stockpiles"])) + 1
        bucket["estimated_kg"] = int(str(bucket["estimated_kg"])) + row_int(pile, "estimated_kg")
        bucket["volume_m3_x10"] = int(str(bucket["volume_m3_x10"])) + row_int(pile, "volume_m3_x10")
    return sorted(totals.values(), key=lambda row: int(str(row["material_id"])))


def count_variance_summary(store: Store, registry: SpecRegistry) -> list[dict[str, object]]:
    """Reconciled counts with signed variance in kg and cents."""
    rows: list[dict[str, object]] = []
    for count in _by_status(store, registry, "inventory-count", "reconciled"):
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
                "variance_bp": variance * 10_000 // book if book else 0,
                "variance_cents": row_int(count, "variance_cents"),
            }
        )
    rows.sort(key=lambda row: (str(row["counted_on"]), str(row["code"])))
    return rows


def quarantine_ageing(
    store: Store, registry: SpecRegistry, *, as_of: str
) -> list[dict[str, object]]:
    """Held quarantine stock with days held, oldest first."""
    require_date("as_of", as_of)
    as_of_date = date.fromisoformat(as_of)
    rows: list[dict[str, object]] = []
    for hold in _by_status(store, registry, "quarantine-hold", "held"):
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


def slot_schedule(store: Store, registry: SpecRegistry, *, slot_on: str) -> list[dict[str, object]]:
    """Loading slots for one day with end minute and free capacity."""
    require_date("slot_on", slot_on)
    rows: list[dict[str, object]] = []
    for slot in list_all_records(store, registry, "loading-slot", filters={"slot_on": slot_on}):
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


def movement_totals(
    store: Store, registry: SpecRegistry, *, since: str, until: str
) -> dict[str, object]:
    """Recorded and verified movement kilograms inside a date range."""
    require_date("since", since)
    require_date("until", until)
    totals: dict[str, object] = {
        "since": since,
        "until": until,
        "movements": 0,
        "in_kg": 0,
        "out_kg": 0,
        "between_kg": 0,
    }
    for movement in list_all_records(store, registry, "bay-movement"):
        if str(movement["status"]) == "void":
            continue
        if not since <= str(movement["moved_on"]) <= until:
            continue
        quantity = row_int(movement, "quantity_kg")
        totals["movements"] = int(str(totals["movements"])) + 1
        if movement["from_bay_id"] is None:
            totals["in_kg"] = int(str(totals["in_kg"])) + quantity
        elif movement["to_bay_id"] is None:
            totals["out_kg"] = int(str(totals["out_kg"])) + quantity
        else:
            totals["between_kg"] = int(str(totals["between_kg"])) + quantity
    return totals


def warehouse_report(store: Store, registry: SpecRegistry, *, as_of: str) -> dict[str, object]:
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
