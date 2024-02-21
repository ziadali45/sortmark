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

from sortmark.money import div_half_up, ratio_bp
from sortmark.records import list_all_records, row_int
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
    prices = {
        row_int(material, "id"): row_int(material, "price_cents_per_tonne")
        for material in list_all_records(store, registry, "material")
    }
    valuations: list[BayValuation] = []
    for bay in list_all_records(store, registry, "storage-bay"):
        material_id = bay["material_id"]
        price = prices.get(material_id, 0) if isinstance(material_id, int) else 0
        current = row_int(bay, "current_kg")
        valuations.append(
            BayValuation(
                bay_id=row_int(bay, "id"),
                code=str(bay["code"]),
                material_id=material_id if isinstance(material_id, int) else None,
                current_kg=current,
                price_cents_per_tonne=price,
                value_cents=div_half_up(current * price, 1000),
            )
        )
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
    as_of_date = date.fromisoformat(as_of)
    aged: list[PileAge] = []
    for pile in list_all_records(store, registry, "stockpile"):
        if str(pile["status"]) in ("depleted", "closed"):
            continue
        formed = date.fromisoformat(str(pile["formed_on"]))
        aged.append(
            PileAge(
                stockpile_id=row_int(pile, "id"),
                code=str(pile["code"]),
                bay_id=row_int(pile, "bay_id"),
                material_id=row_int(pile, "material_id"),
                formed_on=str(pile["formed_on"]),
                age_days=(as_of_date - formed).days,
                estimated_kg=row_int(pile, "estimated_kg"),
                status=str(pile["status"]),
            )
        )
    aged.sort(key=lambda item: (-item.age_days, item.code))
    return aged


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
    grouped: dict[int, list[dict[str, object]]] = {}
    for survey in list_all_records(store, registry, "stockpile-survey"):
        if str(survey["status"]) == "void":
            continue
        grouped.setdefault(row_int(survey, "stockpile_id"), []).append(survey)
    drifts: list[SurveyDrift] = []
    for stockpile_id, surveys in grouped.items():
        ordered = sorted(surveys, key=lambda row: (str(row["surveyed_on"]), row_int(row, "id")))
        latest = ordered[-1]
        latest_kg = row_int(latest, "estimated_kg")
        total_variance = sum(row_int(row, "variance_kg") for row in ordered)
        drifts.append(
            SurveyDrift(
                stockpile_id=stockpile_id,
                surveys=len(ordered),
                latest_on=str(latest["surveyed_on"]),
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
    """Held quarantine kilograms grouped by reason, largest first."""
    grouped: dict[str, HoldReasonTotal] = {}
    holds = list_all_records(store, registry, "quarantine-hold", filters={"status": "held"})
    for hold in holds:
        reason = str(hold["reason"])
        existing = grouped.get(reason)
        if existing is None:
            grouped[reason] = HoldReasonTotal(
                reason=reason,
                holds=1,
                quantity_kg=row_int(hold, "quantity_kg"),
                oldest_held_on=str(hold["held_on"]),
            )
        else:
            grouped[reason] = HoldReasonTotal(
                reason=reason,
                holds=existing.holds + 1,
                quantity_kg=existing.quantity_kg + row_int(hold, "quantity_kg"),
                oldest_held_on=min(existing.oldest_held_on, str(hold["held_on"])),
            )
    totals = list(grouped.values())
    totals.sort(key=lambda item: (-item.quantity_kg, item.reason))
    return totals


@dataclass(frozen=True)
class SlotUse:
    slot_on: str
    slots: int
    capacity_kg: int
    booked_kg: int
    free_kg: int
    booked_bp: int


def slot_utilisation(store: Store, registry: SpecRegistry) -> list[SlotUse]:
    """Booked share of loading capacity by day, cancelled excluded."""
    grouped: dict[str, SlotUse] = {}
    for slot in list_all_records(store, registry, "loading-slot"):
        if str(slot["status"]) == "cancelled":
            continue
        day = str(slot["slot_on"])
        existing = grouped.get(day)
        capacity = row_int(slot, "capacity_kg")
        booked = row_int(slot, "booked_kg")
        if existing is None:
            grouped[day] = SlotUse(day, 1, capacity, booked, capacity - booked, 0)
        else:
            grouped[day] = SlotUse(
                slot_on=day,
                slots=existing.slots + 1,
                capacity_kg=existing.capacity_kg + capacity,
                booked_kg=existing.booked_kg + booked,
                free_kg=existing.free_kg + capacity - booked,
                booked_bp=0,
            )
    uses = [
        SlotUse(
            slot_on=use.slot_on,
            slots=use.slots,
            capacity_kg=use.capacity_kg,
            booked_kg=use.booked_kg,
            free_kg=use.free_kg,
            booked_bp=ratio_bp(use.booked_kg, use.capacity_kg) if use.capacity_kg else 0,
        )
        for use in grouped.values()
    ]
    uses.sort(key=lambda item: item.slot_on)
    return uses
