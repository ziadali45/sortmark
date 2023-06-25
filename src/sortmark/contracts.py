"""Contracts and tenders: award scoring, activation, milestones.

Every figure is exact integer arithmetic through
:mod:`sortmark.money`, rounded half-up once. Multi-step operations
(award, activation, milestone completion, amendment application)
run in one transaction and move records only through their
declared status transitions, so a refused step leaves no
half-awarded tender or half-credited milestone behind. Periodic
price reviews, the expiry sweep and reports live in
:mod:`sortmark.contract_reports`.
"""

from __future__ import annotations

from dataclasses import dataclass

from sortmark.errors import ConflictError, ValidationError
from sortmark.money import BP_WHOLE, bp_share_cents, div_half_up, kg_value_cents, ratio_bp
from sortmark.money import require_non_negative as _require_non_negative
from sortmark.records import create_record, get_record, list_records, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record, update_record
from sortmark.validation import require_date

LIVE_BID_STATUSES = ("submitted", "shortlisted")


def _require_bp(name: str, value: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= BP_WHOLE:
        raise ValidationError(f"{name} must be between 0 and 10000")
    return value


def validate_weights(
    price_weight_bp: int, quality_weight_bp: int, service_weight_bp: int
) -> tuple[int, int, int]:
    """Tender scoring weights: each 0..10000, summing to exactly 10000."""
    weights = (
        _require_bp("price_weight_bp", price_weight_bp),
        _require_bp("quality_weight_bp", quality_weight_bp),
        _require_bp("service_weight_bp", service_weight_bp),
    )
    if sum(weights) != BP_WHOLE:
        raise ValidationError(f"scoring weights must sum to 10000 bp, got {sum(weights)}")
    return weights


def price_score_bp(bid_price_cents: int, lowest_price_cents: int) -> int:
    """Cheapest bid scores 10000; others score lowest/bid, half-up."""
    if isinstance(bid_price_cents, bool) or not isinstance(bid_price_cents, int):
        raise ValidationError("bid_price_cents must be an integer")
    if bid_price_cents <= 0:
        raise ValidationError("bid_price_cents must be positive to score")
    if isinstance(lowest_price_cents, bool) or not isinstance(lowest_price_cents, int):
        raise ValidationError("lowest_price_cents must be an integer")
    if lowest_price_cents <= 0:
        raise ValidationError("lowest_price_cents must be positive to score")
    if lowest_price_cents > bid_price_cents:
        raise ValidationError("lowest_price_cents cannot exceed the bid price")
    return min(BP_WHOLE, div_half_up(lowest_price_cents * BP_WHOLE, bid_price_cents))


def weighted_score_bp(
    price_bp: int,
    quality_bp: int,
    service_bp: int,
    weights: tuple[int, int, int],
) -> int:
    """Weighted bid score in basis points, rounded half-up once."""
    price_weight, quality_weight, service_weight = validate_weights(*weights)
    total = (
        _require_bp("price_bp", price_bp) * price_weight
        + _require_bp("quality_bp", quality_bp) * quality_weight
        + _require_bp("service_bp", service_bp) * service_weight
    )
    return div_half_up(total, BP_WHOLE)


def indexed_price_cents(
    old_price_cents: int, movement_bp: int, *, cap_bp: int, floor_bp: int
) -> tuple[int, int]:
    """Movement clamped to the asymmetric cap/floor collar, applied.

    Returns ``(applied_movement_bp, new_price_cents)``, half-up.
    """
    _require_non_negative("old_price_cents", old_price_cents)
    if isinstance(movement_bp, bool) or not isinstance(movement_bp, int):
        raise ValidationError("movement_bp must be an integer")
    _require_bp("cap_bp", cap_bp)
    _require_bp("floor_bp", floor_bp)
    applied = max(-floor_bp, min(cap_bp, movement_bp))
    new_price = div_half_up(old_price_cents * (BP_WHOLE + applied), BP_WHOLE)
    return applied, new_price


@dataclass(frozen=True)
class CreditBreakdown:
    """Itemised service credit for one missed milestone, in cents."""

    milestone_value_cents: int
    shortfall_kg: int
    shortfall_cents: int
    late_cents: int
    amount_cents: int
    kind: str


def service_credit_cents(
    *,
    target_kg: int,
    achieved_kg: int,
    price_cents_per_tonne: int,
    credit_rate_bp: int,
    days_late: int,
    late_rate_bp_per_day: int,
) -> CreditBreakdown:
    """Exact credit for a short and/or late milestone.

    Shortfall: ``credit_rate_bp`` of the undelivered value. Late:
    ``late_rate_bp_per_day`` per day (capped at 10000 bp) of the
    milestone value. The total never exceeds that value.
    """
    _require_non_negative("target_kg", target_kg)
    _require_non_negative("achieved_kg", achieved_kg)
    _require_non_negative("price_cents_per_tonne", price_cents_per_tonne)
    _require_non_negative("days_late", days_late)
    _require_bp("credit_rate_bp", credit_rate_bp)
    _require_bp("late_rate_bp_per_day", late_rate_bp_per_day)
    value = kg_value_cents(target_kg, price_cents_per_tonne)
    shortfall_kg = max(0, target_kg - achieved_kg)
    shortfall_basis = kg_value_cents(shortfall_kg, price_cents_per_tonne)
    shortfall = bp_share_cents(shortfall_basis, credit_rate_bp)
    late_rate = min(BP_WHOLE, days_late * late_rate_bp_per_day)
    late = bp_share_cents(value, late_rate)
    if shortfall > 0 and late > 0:
        kind = "shortfall_and_late"
    elif shortfall > 0:
        kind = "shortfall"
    elif late > 0:
        kind = "late"
    else:
        kind = "other"
    return CreditBreakdown(
        milestone_value_cents=value,
        shortfall_kg=shortfall_kg,
        shortfall_cents=shortfall,
        late_cents=late,
        amount_cents=min(value, shortfall + late),
        kind=kind,
    )


def fulfilment_bp(delivered_kg: int, committed_kg: int) -> int:
    """Delivered share of a commitment in bp, floored, never overstated."""
    return ratio_bp(delivered_kg, committed_kg)


def _live_bids(store: Store, registry: SpecRegistry, tender_id: int) -> list[dict[str, object]]:
    bids = list_records(store, registry, "tender-bid", filters={"tender_id": tender_id}, limit=1000)
    return [bid for bid in bids if str(bid["status"]) in LIVE_BID_STATUSES]


def score_tender_bids(
    store: Store, registry: SpecRegistry, tender_id: int, *, actor: str = "cli"
) -> list[dict[str, object]]:
    """Score every live bid (price relative to the cheapest) and store it.

    Tender must be open or evaluating, weights summing to 10000 bp.
    Returns bids ranked by total, then price, then id — award order.
    """
    tender = get_record(store, registry, "tender", tender_id)
    if str(tender["status"]) not in ("open", "evaluating"):
        raise ConflictError(f"tender {tender['code']} is {tender['status']}, not scoreable")
    weights = validate_weights(
        row_int(tender, "price_weight_bp"),
        row_int(tender, "quality_weight_bp"),
        row_int(tender, "service_weight_bp"),
    )
    bids = _live_bids(store, registry, tender_id)
    if not bids:
        raise ConflictError(f"tender {tender['code']} has no live bids to score")
    lowest = min(row_int(bid, "price_cents_per_tonne") for bid in bids)
    scored: list[dict[str, object]] = []
    with store.transaction():
        for bid in bids:
            price_bp = price_score_bp(row_int(bid, "price_cents_per_tonne"), lowest)
            total_bp = weighted_score_bp(
                price_bp,
                row_int(bid, "quality_score_bp"),
                row_int(bid, "service_score_bp"),
                weights,
            )
            scored.append(
                update_record(
                    store,
                    registry,
                    "tender-bid",
                    row_int(bid, "id"),
                    {"price_score_bp": price_bp, "total_score_bp": total_bp},
                    actor=actor,
                )
            )
    scored.sort(
        key=lambda bid: (
            -row_int(bid, "total_score_bp"),
            row_int(bid, "price_cents_per_tonne"),
            row_int(bid, "id"),
        )
    )
    return scored


def award_tender(
    store: Store,
    registry: SpecRegistry,
    tender_id: int,
    *,
    contract_code: str,
    line_code: str,
    starts_on: str,
    ends_on: str,
    min_kg_per_month: int = 0,
    actor: str = "cli",
) -> dict[str, object]:
    """Award an evaluating tender to its highest-scored live bid.

    One transaction: re-score, create the draft contract and its
    committed line at the winning price/volume, winner to ``won``,
    other live bids to ``lost``, tender to ``awarded``. Any failure
    rolls the whole award back.
    """
    tender = get_record(store, registry, "tender", tender_id)
    if str(tender["status"]) != "evaluating":
        raise ConflictError(f"tender {tender['code']} is {tender['status']}, not evaluating")
    starts = require_date("starts_on", starts_on)
    ends = require_date("ends_on", ends_on)
    if ends < starts:
        raise ValidationError("ends_on must not be before starts_on")
    _require_non_negative("min_kg_per_month", min_kg_per_month)
    with store.transaction():
        ranked = score_tender_bids(store, registry, tender_id, actor=actor)
        winner = ranked[0]
        contract = create_record(
            store,
            registry,
            "contract",
            {
                "code": contract_code,
                "party_id": row_int(winner, "party_id"),
                "material_id": row_int(tender, "material_id"),
                "price_cents_per_tonne": row_int(winner, "price_cents_per_tonne"),
                "min_kg_per_month": min_kg_per_month,
                "starts_on": starts,
                "ends_on": ends,
            },
            actor=actor,
        )
        line = create_record(
            store,
            registry,
            "contract-line",
            {
                "code": line_code,
                "contract_id": row_int(contract, "id"),
                "material_id": row_int(tender, "material_id"),
                "facility_id": row_int(tender, "facility_id"),
                "committed_kg": row_int(winner, "offered_kg"),
                "price_cents_per_tonne": row_int(winner, "price_cents_per_tonne"),
                "starts_on": starts,
                "ends_on": ends,
            },
            actor=actor,
        )
        for bid in ranked:
            target = "won" if row_int(bid, "id") == row_int(winner, "id") else "lost"
            transition_record(
                store, registry, "tender-bid", row_int(bid, "id"), target, actor=actor
            )
        update_record(
            store,
            registry,
            "tender",
            tender_id,
            {"awarded_contract_id": row_int(contract, "id")},
            actor=actor,
        )
        awarded = transition_record(store, registry, "tender", tender_id, "awarded", actor=actor)
    return {"tender": awarded, "contract": contract, "line": line, "winner": winner}


def _contract_rows(
    store: Store, registry: SpecRegistry, entity: str, contract_id: int
) -> list[dict[str, object]]:
    return list_records(store, registry, entity, filters={"contract_id": contract_id}, limit=1000)


def activation_blockers(
    store: Store, registry: SpecRegistry, contract_id: int, *, on_date: str
) -> tuple[str, ...]:
    """Reasons a draft contract may not go active on ``on_date``.

    Gated on paperwork: a signed amendment dated on/before
    ``on_date``, insurance cover declared on a signed amendment
    reaching ``on_date``, an unended term, a committed line.
    """
    contract = get_record(store, registry, "contract", contract_id)
    require_date("on_date", on_date)
    blockers: list[str] = []
    if str(contract["status"]) != "draft":
        blockers.append(f"contract {contract['code']} is {contract['status']}, not draft")
    if str(contract["ends_on"]) < on_date:
        blockers.append(f"contract {contract['code']} ended {contract['ends_on']}")
    amendments = _contract_rows(store, registry, "contract-amendment", contract_id)
    signed = [
        row
        for row in amendments
        if str(row["status"]) in ("signed", "applied") and str(row["signed_on"])
    ]
    if not signed:
        blockers.append(f"contract {contract['code']} has no signed amendment")
    elif min(str(row["signed_on"]) for row in signed) > on_date:
        blockers.append(f"contract {contract['code']} amendment signed after {on_date}")
    cover = [str(row["insurance_expires_on"]) for row in signed if str(row["insurance_expires_on"])]
    if signed and not cover:
        blockers.append(f"contract {contract['code']} has no insurance expiry declared")
    elif cover and max(cover) < on_date:
        blockers.append(f"contract {contract['code']} insurance expired {max(cover)}")
    lines = _contract_rows(store, registry, "contract-line", contract_id)
    if not any(str(row["status"]) in ("pending", "active") for row in lines):
        blockers.append(f"contract {contract['code']} has no committed line")
    return tuple(blockers)


def activate_contract(
    store: Store, registry: SpecRegistry, contract_id: int, *, on_date: str, actor: str = "cli"
) -> dict[str, object]:
    """Activate a draft contract and its pending lines atomically."""
    blockers = activation_blockers(store, registry, contract_id, on_date=on_date)
    if blockers:
        raise ConflictError("; ".join(blockers))
    with store.transaction():
        contract = transition_record(
            store, registry, "contract", contract_id, "active", actor=actor
        )
        for line in _contract_rows(store, registry, "contract-line", contract_id):
            if str(line["status"]) == "pending":
                transition_record(
                    store, registry, "contract-line", row_int(line, "id"), "active", actor=actor
                )
    return contract


def record_delivery(
    store: Store,
    registry: SpecRegistry,
    line_id: int,
    *,
    kg: int,
    on_date: str,
    actor: str = "cli",
) -> dict[str, object]:
    """Record delivered kg against an active line of an active contract.

    ``on_date`` must fall inside the line term; reaching the
    commitment fulfils the line in the same transaction.
    Over-delivery is recorded, not refused.
    """
    if isinstance(kg, bool) or not isinstance(kg, int) or kg <= 0:
        raise ValidationError("kg must be a positive integer")
    require_date("on_date", on_date)
    line = get_record(store, registry, "contract-line", line_id)
    if str(line["status"]) != "active":
        raise ConflictError(f"contract line {line['code']} is {line['status']}, not active")
    contract = get_record(store, registry, "contract", row_int(line, "contract_id"))
    if str(contract["status"]) != "active":
        raise ConflictError(f"contract {contract['code']} is {contract['status']}, not active")
    if not str(line["starts_on"]) <= on_date <= str(line["ends_on"]):
        raise ConflictError(f"delivery {on_date} is outside line {line['code']} term")
    delivered = row_int(line, "delivered_kg") + kg
    with store.transaction():
        updated = update_record(
            store, registry, "contract-line", line_id, {"delivered_kg": delivered}, actor=actor
        )
        if delivered >= row_int(line, "committed_kg") > 0:
            updated = transition_record(
                store, registry, "contract-line", line_id, "fulfilled", actor=actor
            )
    return updated


def sign_amendment(
    store: Store,
    registry: SpecRegistry,
    amendment_id: int,
    *,
    signed_on: str,
    insurance_expires_on: str = "",
    actor: str = "cli",
) -> dict[str, object]:
    """Sign a draft amendment, recording signature and insurance dates."""
    require_date("signed_on", signed_on)
    if insurance_expires_on:
        require_date("insurance_expires_on", insurance_expires_on)
    amendment = get_record(store, registry, "contract-amendment", amendment_id)
    if str(amendment["status"]) != "draft":
        raise ConflictError(f"amendment {amendment['code']} is {amendment['status']}, not draft")
    values: dict[str, object] = {"signed_on": signed_on}
    if insurance_expires_on:
        values["insurance_expires_on"] = insurance_expires_on
    with store.transaction():
        update_record(store, registry, "contract-amendment", amendment_id, values, actor=actor)
        return transition_record(
            store, registry, "contract-amendment", amendment_id, "signed", actor=actor
        )


def apply_amendment(
    store: Store, registry: SpecRegistry, amendment_id: int, *, actor: str = "cli"
) -> dict[str, object]:
    """Apply a signed amendment to its contract (or line) atomically.

    Extensions move ``ends_on`` forward only; price changes need a
    positive price; volume changes never drive a commitment
    negative; insurance renewals must declare the new cover date.
    """
    amendment = get_record(store, registry, "contract-amendment", amendment_id)
    if str(amendment["status"]) != "signed":
        raise ConflictError(f"amendment {amendment['code']} is {amendment['status']}, not signed")
    contract = get_record(store, registry, "contract", row_int(amendment, "contract_id"))
    kind = str(amendment["kind"])
    with store.transaction():
        if kind == "extension":
            new_ends = str(amendment["new_ends_on"])
            if not new_ends or new_ends <= str(contract["ends_on"]):
                raise ValidationError("extension must move ends_on forward")
            update_record(
                store,
                registry,
                "contract",
                row_int(contract, "id"),
                {"ends_on": new_ends},
                actor=actor,
            )
        elif kind == "price_change":
            new_price = row_int(amendment, "new_price_cents_per_tonne")
            if new_price <= 0:
                raise ValidationError("price_change needs a positive new price")
            update_record(
                store,
                registry,
                "contract",
                row_int(contract, "id"),
                {"price_cents_per_tonne": new_price},
                actor=actor,
            )
        elif kind == "volume_change":
            if amendment["line_id"] is None:
                raise ValidationError("volume_change needs a contract line")
            line = get_record(store, registry, "contract-line", row_int(amendment, "line_id"))
            committed = row_int(line, "committed_kg") + row_int(amendment, "delta_kg")
            if committed < 0:
                raise ValidationError("volume_change would make committed_kg negative")
            update_record(
                store,
                registry,
                "contract-line",
                row_int(line, "id"),
                {"committed_kg": committed},
                actor=actor,
            )
        elif kind == "insurance_renewal" and not str(amendment["insurance_expires_on"]):
            raise ValidationError("insurance_renewal needs insurance_expires_on")
        return transition_record(
            store, registry, "contract-amendment", amendment_id, "applied", actor=actor
        )
