"""Water read models: tank standings, use by area, open leaks.

Reports filter by status in SQL where a status decides inclusion
and aggregate exact litres and basis points in one pass. Open
leaks age from their reported date; a tank below its low level
is visible beside the sources that could refill it.
"""

from __future__ import annotations

from sortmark.records import list_all_records, row_int, rows_by_status
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.validation import require_date
from sortmark.water import tank_clean_due, tank_fill_bp, tank_standing, water_cost_cents


def tank_standings(
    store: Store, registry: SpecRegistry, *, on_date: str
) -> list[dict[str, object]]:
    """Every live tank by fill share, emptiest first."""
    require_date("on_date", on_date)
    rows: list[dict[str, object]] = []
    tanks = rows_by_status(store, registry, "water-tank", ("in_service", "cleaning", "repair"))
    for tank in tanks:
        capacity = row_int(tank, "capacity_litres")
        current = row_int(tank, "current_litres")
        rows.append(
            {
                "tank_id": row_int(tank, "id"),
                "code": str(tank["code"]),
                "label": str(tank["label"]),
                "facility_id": row_int(tank, "facility_id"),
                "status": str(tank["status"]),
                "capacity_litres": capacity,
                "current_litres": current,
                "headroom_litres": capacity - current,
                "fill_bp": tank_fill_bp(capacity, current),
                "standing": tank_standing(capacity, current, row_int(tank, "low_level_litres")),
                "cleaning": tank_clean_due(str(tank["cleaned_on"]), on_date),
            }
        )
    rows.sort(key=lambda row: (row_int(row, "fill_bp"), str(row["code"])))
    return rows


def use_by_area(store: Store, registry: SpecRegistry) -> list[dict[str, object]]:
    """Dust and washdown litres grouped by area, heaviest first."""
    totals: dict[str, dict[str, int]] = {}
    for entity, key in (("dust-suppression-run", "dust_litres"), ("washdown-event", "wash_litres")):
        for row in list_all_records(store, registry, entity, filters={"status": "recorded"}):
            area = str(row["area"])
            bucket = totals.setdefault(area, {"dust_litres": 0, "wash_litres": 0, "events": 0})
            bucket[key] += row_int(row, "litres_used")
            bucket["events"] += 1
    rows: list[dict[str, object]] = [
        {
            "area": area,
            "dust_litres": bucket["dust_litres"],
            "wash_litres": bucket["wash_litres"],
            "total_litres": bucket["dust_litres"] + bucket["wash_litres"],
            "events": bucket["events"],
        }
        for area, bucket in totals.items()
    ]
    rows.sort(key=lambda row: (-row_int(row, "total_litres"), str(row["area"])))
    return rows


def source_use(store: Store, registry: SpecRegistry, *, on_date: str) -> list[dict[str, object]]:
    """Each source with its daily limit, cost rate and standing."""
    require_date("on_date", on_date)
    rows: list[dict[str, object]] = []
    for source in list_all_records(store, registry, "water-source"):
        limit = row_int(source, "daily_limit_litres")
        rows.append(
            {
                "source_id": row_int(source, "id"),
                "code": str(source["code"]),
                "label": str(source["label"]),
                "kind": str(source["kind"]),
                "status": str(source["status"]),
                "daily_limit_litres": limit,
                "cost_cents_per_kilolitre": row_int(source, "cost_cents_per_kilolitre"),
                "full_limit_cost_cents": water_cost_cents(
                    limit, row_int(source, "cost_cents_per_kilolitre")
                ),
            }
        )
    rows.sort(key=lambda row: (str(row["status"]), str(row["code"])))
    return rows
