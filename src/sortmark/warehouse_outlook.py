"""Warehouse bay outlook: days until each bay fills.

Split from :mod:`sortmark.warehouse_insights`, which
re-exports these names.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from sortmark.errors import ValidationError
from sortmark.records import row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.validation import require_date


@dataclass(frozen=True)
class BayOutlook:
    bay_id: int
    code: str
    free_kg: int
    net_in_kg: int
    movement_days: int
    days_to_full: int | None


def bay_outlook(
    store: Store, registry: SpecRegistry, *, since: str, until: str
) -> list[BayOutlook]:
    """Days until each bay fills at its recent net inbound rate.

    Net movement inside the window is inbound minus outbound
    kilograms for that bay. A bay with no net inbound movement
    reports ``None`` rather than a fabricated horizon; a full
    bay reports zero days. The rate uses whole window days, so
    a short window with one large load reads as fast filling.
    """
    require_date("since", since)
    require_date("until", until)
    window_days = (date.fromisoformat(until) - date.fromisoformat(since)).days + 1
    if window_days <= 0:
        raise ValidationError("until must not be before since")
    rows = store.query(
        "SELECT b.id AS bay_id, b.code, b.capacity_kg, b.current_kg, "
        "COALESCE((SELECT SUM(quantity_kg) FROM bay_movements "
        "WHERE to_bay_id = b.id AND status != 'void' "
        "AND moved_on >= ? AND moved_on <= ?), 0) "
        "- COALESCE((SELECT SUM(quantity_kg) FROM bay_movements "
        "WHERE from_bay_id = b.id AND status != 'void' "
        "AND moved_on >= ? AND moved_on <= ?), 0) AS net_in_kg "
        "FROM storage_bays b",
        (since, until, since, until),
    )
    outlooks: list[BayOutlook] = []
    for bay in rows:
        free = row_int(bay, "capacity_kg") - row_int(bay, "current_kg")
        net_in = row_int(bay, "net_in_kg")
        if free <= 0:
            days: int | None = 0
        elif net_in <= 0:
            days = None
        else:
            days = free * window_days // net_in
        outlooks.append(
            BayOutlook(
                bay_id=row_int(bay, "bay_id"),
                code=str(bay["code"]),
                free_kg=free,
                net_in_kg=net_in,
                movement_days=window_days,
                days_to_full=days,
            )
        )
    outlooks.sort(
        key=lambda item: (
            item.days_to_full is None,
            item.days_to_full if item.days_to_full is not None else 0,
            item.code,
        )
    )
    return outlooks
