"""Contracts and tenders: award, activation and milestones.

Pure scoring, indexation and service-credit rules live in
:mod:`sortmark.contract_rules` and are re-exported here.
Multi-step operations (award, activation, amendment
application) run in one transaction and move records only
through their declared status transitions, so a refused
step leaves no half-awarded tender behind. Milestone
settlement, periodic price reviews, the expiry sweep and
reports live in :mod:`sortmark.contract_reports`.
"""

from __future__ import annotations

from sortmark.contract_rules import CreditBreakdown as CreditBreakdown
from sortmark.contract_rules import fulfilment_bp as fulfilment_bp
from sortmark.contract_rules import indexed_price_cents as indexed_price_cents
from sortmark.contract_rules import price_score_bp as price_score_bp
from sortmark.contract_rules import service_credit_cents as service_credit_cents
from sortmark.contract_rules import validate_weights as validate_weights
from sortmark.contract_rules import weighted_score_bp as weighted_score_bp
from sortmark.errors import ConflictError, ValidationError
from sortmark.money import require_non_negative as _require_non_negative
from sortmark.records import create_record, get_record, list_all_records, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record, update_record
from sortmark.validation import require_date

LIVE_BID_STATUSES = ("submitted", "shortlisted")


def _live_bids(store: Store, registry: SpecRegistry, tender_id: int) -> list[dict[str, object]]:
    bids = list_all_records(store, registry, "tender-bid", filters={"tender_id": tender_id})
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
    return list_all_records(store, registry, entity, filters={"contract_id": contract_id})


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
