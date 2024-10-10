"""Warehouse insights: valuation, ageing, outlook and alerts.

These read models answer the questions a yard manager asks after
the basic utilisation report: what is the stock worth, how old
is each pile, how far surveys drift from book, where quarantine
stock concentrates, how loading capacity is being used, and
which bays need attention before they block inbound loads.
Valuation uses each material's catalogue price per tonne and
rounds half-up once per bay, never per kilogram.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from sortmark.errors import ValidationError
from sortmark.money import div_half_up, ratio_bp
from sortmark.records import row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.validation import require_date


@dataclass(frozen=True)
class BayValuation:
    bay_id: int
    code: str
    material_id: int | None
    current_kg: int
    price_cents_per_tonne: int
    value_cents: int


def bay_valuations(store: Store, registry: SpecRegistry) -> list[BayValuation]:
    """Value each bay's balance at its material catalogue price.

    Bays without an assigned material carry no catalogue price,
    so they report zero value rather than a guessed price; the
    unvalued kilograms stay visible in the yard total below.
    """
    rows = store.query(
        "SELECT b.id AS bay_id, b.code, b.material_id, b.current_kg, "
        "COALESCE(m.price_cents_per_tonne, 0) AS price_cents_per_tonne "
        "FROM storage_bays b LEFT JOIN materials m ON m.id = b.material_id"
    )
    valuations = [
        BayValuation(
            bay_id=row_int(row, "bay_id"),
            code=str(row["code"]),
            material_id=row["material_id"] if isinstance(row["material_id"], int) else None,
            current_kg=row_int(row, "current_kg"),
            price_cents_per_tonne=row_int(row, "price_cents_per_tonne"),
            value_cents=div_half_up(
                row_int(row, "current_kg") * row_int(row, "price_cents_per_tonne"), 1000
            ),
        )
        for row in rows
    ]
    valuations.sort(key=lambda item: (-item.value_cents, item.code))
    return valuations


def yard_valuation(store: Store, registry: SpecRegistry) -> dict[str, int]:
    """Total valued and unvalued kilograms across every bay."""
    valued_kg = 0
    unvalued_kg = 0
    total_cents = 0
    for valuation in bay_valuations(store, registry):
        total_cents += valuation.value_cents
        if valuation.material_id is None:
            unvalued_kg += valuation.current_kg
        else:
            valued_kg += valuation.current_kg
    return {
        "valued_kg": valued_kg,
        "unvalued_kg": unvalued_kg,
        "value_cents": total_cents,
    }


@dataclass(frozen=True)
class PileAge:
    stockpile_id: int
    code: str
    bay_id: int
    material_id: int
    formed_on: str
    age_days: int
    estimated_kg: int
    status: str


def stockpile_ageing(store: Store, registry: SpecRegistry, *, as_of: str) -> list[PileAge]:
    """Live stockpiles by age, oldest first, for rotation checks."""
    require_date("as_of", as_of)
    rows = store.query(
        "SELECT id, code, bay_id, material_id, formed_on, "
        "CAST(julianday(?) - julianday(formed_on) AS INTEGER) AS age_days, "
        "estimated_kg, status FROM stockpiles "
        "WHERE status NOT IN ('depleted', 'closed') "
        "ORDER BY age_days DESC, code",
        (as_of,),
    )
    return [
        PileAge(
            stockpile_id=row_int(pile, "id"),
            code=str(pile["code"]),
            bay_id=row_int(pile, "bay_id"),
            material_id=row_int(pile, "material_id"),
            formed_on=str(pile["formed_on"]),
            age_days=row_int(pile, "age_days"),
            estimated_kg=row_int(pile, "estimated_kg"),
            status=str(pile["status"]),
        )
        for pile in rows
    ]


@dataclass(frozen=True)
class SurveyDrift:
    stockpile_id: int
    surveys: int
    latest_on: str
    latest_estimated_kg: int
    total_variance_kg: int
    drift_bp: int


def survey_drift(store: Store, registry: SpecRegistry) -> list[SurveyDrift]:
    """Per-pile survey drift: how far estimates move between surveys.

    Drift is total signed variance against the latest estimate,
    in basis points, so a pile repeatedly surveyed down shows a
    negative drift that stock accounting should investigate.
    Void surveys are excluded; they never restated the pile.
    """
    rows = store.query(
        "SELECT s.stockpile_id, COUNT(*) AS surveys, "
        "SUM(s.variance_kg) AS total_variance_kg, "
        "(SELECT l.surveyed_on FROM stockpile_surveys l "
        "WHERE l.stockpile_id = s.stockpile_id AND l.status != 'void' "
        "ORDER BY l.surveyed_on DESC, l.id DESC LIMIT 1) AS latest_on, "
        "(SELECT l.estimated_kg FROM stockpile_surveys l "
        "WHERE l.stockpile_id = s.stockpile_id AND l.status != 'void' "
        "ORDER BY l.surveyed_on DESC, l.id DESC LIMIT 1) AS latest_estimated_kg "
        "FROM stockpile_surveys s WHERE s.status != 'void' "
        "GROUP BY s.stockpile_id"
    )
    drifts: list[SurveyDrift] = []
    for row in rows:
        latest_kg = row_int(row, "latest_estimated_kg")
        total_variance = row_int(row, "total_variance_kg")
        drifts.append(
            SurveyDrift(
                stockpile_id=row_int(row, "stockpile_id"),
                surveys=row_int(row, "surveys"),
                latest_on=str(row["latest_on"]),
                latest_estimated_kg=latest_kg,
                total_variance_kg=total_variance,
                drift_bp=total_variance * 10_000 // latest_kg if latest_kg else 0,
            )
        )
    drifts.sort(key=lambda item: (item.drift_bp, item.stockpile_id))
    return drifts


@dataclass(frozen=True)
class HoldReasonTotal:
    reason: str
    holds: int
    quantity_kg: int
    oldest_held_on: str


def quarantine_by_reason(store: Store, registry: SpecRegistry) -> list[HoldReasonTotal]:
    """Held quarantine kilograms grouped by reason, largest first.

    Aggregated in SQL; ``registry`` stays in the signature for the
    insight-module convention even though no spec lookup is needed.
    """
    rows = store.query(
        "SELECT reason, COUNT(*) AS holds, SUM(quantity_kg) AS quantity_kg, "
        "MIN(held_on) AS oldest_held_on FROM quarantine_holds "
        "WHERE status = 'held' GROUP BY reason "
        "ORDER BY quantity_kg DESC, reason"
    )
    return [
        HoldReasonTotal(
            reason=str(row["reason"]),
            holds=row_int(row, "holds"),
            quantity_kg=row_int(row, "quantity_kg"),
            oldest_held_on=str(row["oldest_held_on"]),
        )
        for row in rows
    ]


@dataclass(frozen=True)
class SlotUse:
    slot_on: str
    slots: int
    capacity_kg: int
    booked_kg: int
    free_kg: int
    booked_bp: int


def slot_utilisation(store: Store, registry: SpecRegistry) -> list[SlotUse]:
    """Booked share of loading capacity by day, cancelled excluded.

    Aggregated in SQL; only the basis-point division happens here.
    """
    rows = store.query(
        "SELECT slot_on, COUNT(*) AS slots, SUM(capacity_kg) AS capacity_kg, "
        "SUM(booked_kg) AS booked_kg FROM loading_slots "
        "WHERE status != 'cancelled' GROUP BY slot_on ORDER BY slot_on"
    )
    uses: list[SlotUse] = []
    for row in rows:
        capacity = row_int(row, "capacity_kg")
        booked = row_int(row, "booked_kg")
        uses.append(
            SlotUse(
                slot_on=str(row["slot_on"]),
                slots=row_int(row, "slots"),
                capacity_kg=capacity,
                booked_kg=booked,
                free_kg=capacity - booked,
                booked_bp=ratio_bp(booked, capacity) if capacity else 0,
            )
        )
    return uses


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


@dataclass(frozen=True)
class WarehouseAlert:
    kind: str
    code: str
    detail: str
    quantity_kg: int


def warehouse_alerts(
    store: Store, registry: SpecRegistry, *, as_of: str, hold_days: int = 14
) -> list[WarehouseAlert]:
    """Bays and holds needing action: full, near-full, stale holds.

    Near-full means at least 9000 bp utilised but not yet full.
    A stale hold has been held strictly longer than ``hold_days``.
    """
    require_date("as_of", as_of)
    as_of_date = date.fromisoformat(as_of)
    alerts: list[WarehouseAlert] = []
    bays = store.query(
        "SELECT code, capacity_kg, current_kg FROM storage_bays "
        "WHERE capacity_kg > 0 AND current_kg * 10000 >= capacity_kg * 9000"
    )
    for bay in bays:
        capacity = row_int(bay, "capacity_kg")
        current = row_int(bay, "current_kg")
        if capacity and current >= capacity:
            alerts.append(WarehouseAlert("bay_full", str(bay["code"]), "bay at capacity", current))
        elif capacity and ratio_bp(current, capacity) >= 9000:
            alerts.append(
                WarehouseAlert(
                    "bay_near_full",
                    str(bay["code"]),
                    f"bay at {ratio_bp(current, capacity)} bp of capacity",
                    current,
                )
            )
    held = store.query(
        "SELECT code, held_on, reason, quantity_kg FROM quarantine_holds "
        "WHERE status = 'held' AND julianday(?) - julianday(held_on) > ?",
        (as_of, hold_days),
    )
    for hold in held:
        age = (as_of_date - date.fromisoformat(str(hold["held_on"]))).days
        if age > hold_days:
            alerts.append(
                WarehouseAlert(
                    "hold_stale",
                    str(hold["code"]),
                    f"held {age} days for {hold['reason']}",
                    row_int(hold, "quantity_kg"),
                )
            )
    alerts.sort(key=lambda item: (item.kind, item.code))
    return alerts
