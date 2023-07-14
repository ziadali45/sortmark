"""Inbound quality logic: scorecards, appeals and shared helpers.

A supplier scorecard aggregates decided loads (accepted, processed
or rejected) for one party at one facility over a period: counts and
kilograms are exact sums, contamination is the kilogram-weighted
mean in basis points and acceptance is the accepted share of decided
loads, both rounded half-up exactly once through ``money``. A
rejection appeal contests a rejected load: the fee is priced from
net weight plus a flat charge, and deciding the appeal records the
outcome and the exact fee reversal in cents. Contamination audits
live in ``inbound_audits`` and sampling in ``inbound_sampling``.

Status only ever changes through the transition engine, and every
multi-step operation runs in one transaction, so a failure part-way
leaves no half-published scorecard or half-decided appeal behind.
"""

from __future__ import annotations

from datetime import date

from sortmark.errors import ConflictError, ValidationError
from sortmark.quality_rules import (
    GRADE_BANDS,
    acceptance_bp,
    check_date_order,
    classify_contamination,
    rate_bp,
    rejection_bp,
    rejection_fee_cents,
    reversal_for,
    supplier_grade_for,
    weighted_contamination_bp,
)
from sortmark.records import create_record, get_record
from sortmark.records import row_int as _int
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record, update_record

__all__ = [
    "GRADE_BANDS",
    "acceptance_bp",
    "check_date_order",
    "classify_contamination",
    "rate_bp",
    "rejection_bp",
    "rejection_fee_cents",
    "reversal_for",
    "supplier_grade_for",
    "weighted_contamination_bp",
]


def build_scorecard(
    store: Store,
    registry: SpecRegistry,
    *,
    code: str,
    party_id: int,
    facility_id: int,
    period_start: str,
    period_end: str,
    material_id: int | None = None,
    actor: str = "cli",
) -> dict[str, object]:
    """Build a draft scorecard from decided loads in a period.

    Only decided loads count: accepted and processed loads are the
    accepted side, rejected loads the other; a load still merely
    received has no verdict yet and is excluded. The party must be a
    supplier or council, the kinds that deliver inbound material.
    """
    check_date_order("period_start", period_start, "period_end", period_end)
    party = get_record(store, registry, "party", party_id)
    if party["kind"] not in ("supplier", "council"):
        raise ValidationError(f"party {party['code']} is a {party['kind']}, not a supplier")
    get_record(store, registry, "facility", facility_id)
    if material_id is not None:
        get_record(store, registry, "material", material_id)
    clause = "AND material_id = ?" if material_id is not None else ""
    params: tuple[object, ...] = (party_id, facility_id, period_start, period_end)
    if material_id is not None:
        params = (*params, material_id)
    loads = store.query(
        "SELECT net_kg, contamination_bp, status FROM inbound_loads "
        "WHERE party_id = ? AND facility_id = ? "
        "AND arrived_on BETWEEN ? AND ? "
        f"AND status IN ('accepted', 'processed', 'rejected') {clause}",
        params,
    )
    accepted = [load for load in loads if load["status"] in ("accepted", "processed")]
    rejected = [load for load in loads if load["status"] == "rejected"]
    contamination = weighted_contamination_bp(
        (_int(load, "net_kg"), _int(load, "contamination_bp")) for load in loads
    )
    acceptance = acceptance_bp(len(accepted), len(loads))
    values: dict[str, object] = {
        "code": code,
        "party_id": party_id,
        "facility_id": facility_id,
        "period_start": period_start,
        "period_end": period_end,
        "load_count": len(loads),
        "accepted_count": len(accepted),
        "rejected_count": len(rejected),
        "net_kg": sum(_int(load, "net_kg") for load in loads),
        "accepted_kg": sum(_int(load, "net_kg") for load in accepted),
        "rejected_kg": sum(_int(load, "net_kg") for load in rejected),
        "contamination_bp": contamination,
        "acceptance_bp": acceptance,
        "grade": supplier_grade_for(contamination, acceptance) if loads else "ungraded",
    }
    if material_id is not None:
        values["material_id"] = material_id
    return create_record(store, registry, "supplier-scorecard", values, actor=actor)


def publish_scorecard(
    store: Store, registry: SpecRegistry, scorecard_id: int, *, actor: str = "cli"
) -> dict[str, object]:
    """Publish a draft scorecard, superseding the previous edition.

    Any other published scorecard for the same party, facility,
    period and material scope is superseded in the same transaction,
    so there is never a moment with two published editions — and if
    this scorecard cannot publish, the old edition stays published.
    """
    card = get_record(store, registry, "supplier-scorecard", scorecard_id)
    with store.transaction():
        others = store.query(
            "SELECT id FROM supplier_scorecards WHERE id != ? AND party_id = ? "
            "AND facility_id = ? AND period_start = ? AND period_end = ? "
            "AND material_id IS ? AND status = 'published'",
            (
                scorecard_id,
                card["party_id"],
                card["facility_id"],
                card["period_start"],
                card["period_end"],
                card["material_id"],
            ),
        )
        for other in others:
            transition_record(
                store, registry, "supplier-scorecard", _int(other, "id"), "superseded", actor=actor
            )
        return transition_record(
            store, registry, "supplier-scorecard", scorecard_id, "published", actor=actor
        )


APPEAL_WINDOW_DAYS = 28


def lodge_appeal(
    store: Store,
    registry: SpecRegistry,
    *,
    code: str,
    load_id: int,
    grounds: str,
    lodged_on: str,
    fee_cents_per_tonne: int = 0,
    flat_fee_cents: int = 0,
    actor: str = "cli",
) -> dict[str, object]:
    """Lodge an appeal against a rejected load, pricing the fee.

    The load must actually be rejected, the appeal must arrive
    within the appeal window of the load's arrival, and no other
    live or decided appeal may exist for the load — a withdrawn
    appeal may be re-lodged. The fee is the weight charge on net
    kilograms plus the flat fee, in exact integer cents.
    """
    load = get_record(store, registry, "load", load_id)
    if load["status"] != "rejected":
        raise ConflictError(f"load {load['code']} is {load['status']}, not rejected")
    check_date_order("arrived_on", str(load["arrived_on"]), "lodged_on", lodged_on)
    elapsed = (date.fromisoformat(lodged_on) - date.fromisoformat(str(load["arrived_on"]))).days
    if elapsed > APPEAL_WINDOW_DAYS:
        raise ValidationError(
            f"lodged_on ({lodged_on}) is {elapsed} days after arrival, "
            f"outside the {APPEAL_WINDOW_DAYS}-day appeal window"
        )
    existing = store.query_one(
        "SELECT code, status FROM rejection_appeals WHERE load_id = ? "
        "AND status IN ('submitted', 'under_review', 'decided') ORDER BY id LIMIT 1",
        (load_id,),
    )
    if existing is not None:
        raise ConflictError(
            f"load {load['code']} already has appeal {existing['code']} ({existing['status']})"
        )
    return create_record(
        store,
        registry,
        "rejection-appeal",
        {
            "code": code,
            "load_id": load_id,
            "party_id": load["party_id"],
            "grounds": grounds,
            "fee_cents": rejection_fee_cents(
                _int(load, "net_kg"), fee_cents_per_tonne, flat_fee_cents
            ),
            "lodged_on": lodged_on,
        },
        actor=actor,
    )


def review_appeal(
    store: Store, registry: SpecRegistry, appeal_id: int, *, actor: str = "cli"
) -> dict[str, object]:
    """Move a submitted appeal under review."""
    return transition_record(
        store, registry, "rejection-appeal", appeal_id, "under_review", actor=actor
    )


def withdraw_appeal(
    store: Store, registry: SpecRegistry, appeal_id: int, *, actor: str = "cli"
) -> dict[str, object]:
    """Withdraw a submitted or under-review appeal."""
    return transition_record(
        store, registry, "rejection-appeal", appeal_id, "withdrawn", actor=actor
    )


def decide_appeal(
    store: Store,
    registry: SpecRegistry,
    appeal_id: int,
    *,
    outcome: str,
    decided_on: str,
    reversal_bp: int = 0,
    decision_note: str = "",
    actor: str = "cli",
) -> dict[str, object]:
    """Decide an under-review appeal and record the fee reversal.

    Outcome, reversal cents, reversal basis points, decision date
    and note are written in the same transaction as the status
    change, so a decided appeal always carries its exact reversal.
    """
    appeal = get_record(store, registry, "rejection-appeal", appeal_id)
    check_date_order("lodged_on", str(appeal["lodged_on"]), "decided_on", decided_on)
    reversal_cents, effective_bp = reversal_for(_int(appeal, "fee_cents"), outcome, reversal_bp)
    with store.transaction():
        transition_record(store, registry, "rejection-appeal", appeal_id, "decided", actor=actor)
        return update_record(
            store,
            registry,
            "rejection-appeal",
            appeal_id,
            {
                "outcome": outcome,
                "reversal_cents": reversal_cents,
                "reversal_bp": effective_bp,
                "decided_on": decided_on,
                "decision_note": decision_note,
            },
            actor=actor,
        )
