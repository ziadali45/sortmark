"""Tyre recovery targets: setting and assessment."""

from __future__ import annotations

from sortmark.errors import ConflictError
from sortmark.money import require_positive
from sortmark.records import create_record, get_record, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record, update_record
from sortmark.tyres import (
    daily_rate_grams,
    target_attainment_bp,
    target_shortfall_grams,
    target_standing,
    target_surplus_grams,
)
from sortmark.validation import require_date, require_text


def set_tyre_target(
    store: Store,
    registry: SpecRegistry,
    *,
    code: str,
    facility_id: int,
    label: str,
    period_start: str,
    period_days: int,
    target_grams: int,
    actor: str = "cli",
) -> dict[str, object]:
    """Set a usable-grams recovery target for a period.

    The daily rate the target implies is reported with it,
    so a period goal is set against the intake rhythm the
    sources actually deliver.
    """
    require_date("period_start", period_start)
    require_text("label", label)
    require_positive("period_days", period_days)
    require_positive("target_grams", target_grams)
    with store.transaction():
        target = create_record(
            store,
            registry,
            "tyre-target",
            {
                "code": code,
                "facility_id": facility_id,
                "label": label,
                "period_start": period_start,
                "period_days": period_days,
                "target_grams": target_grams,
                "achieved_grams": 0,
                "attainment_bp": 0,
            },
            actor=actor,
        )
    return {
        "target": target,
        "target_grams": target_grams,
        "daily_rate_grams": daily_rate_grams(target_grams, period_days),
    }


def assess_tyre_target(
    store: Store,
    registry: SpecRegistry,
    target_id: int,
    *,
    actor: str = "cli",
) -> dict[str, object]:
    """Close a target met or missed on usable grams received.

    Achieved grams are summed in SQL from non-rejected tyre
    lots received at the facility inside the target period,
    inside the same transaction as the update and the move
    to met or missed, so the verdict and its grams agree.
    """
    with store.transaction():
        target = get_record(store, registry, "tyre-target", target_id)
        if str(target["status"]) != "active":
            raise ConflictError(f"tyre target {target['code']} is {target['status']}")
        row = store.query_one(
            "SELECT COALESCE(SUM(usable_grams), 0) AS achieved_grams, "
            "COUNT(*) AS lots FROM tyre_lots "
            "WHERE facility_id = ? AND status != 'rejected' "
            "AND received_on >= ? "
            "AND received_on < date(?, '+' || ? || ' days')",
            (
                row_int(target, "facility_id"),
                str(target["period_start"]),
                str(target["period_start"]),
                row_int(target, "period_days"),
            ),
        )
        achieved = row_int(row, "achieved_grams") if row else 0
        lots = row_int(row, "lots") if row else 0
        target_grams = row_int(target, "target_grams")
        attainment = target_attainment_bp(achieved, target_grams)
        update_record(
            store,
            registry,
            "tyre-target",
            target_id,
            {"achieved_grams": achieved, "attainment_bp": attainment},
            actor=actor,
        )
        outcome = "met" if achieved >= target_grams else "missed"
        closed = transition_record(store, registry, "tyre-target", target_id, outcome, actor=actor)
    return {
        "target": closed,
        "outcome": outcome,
        "lots": lots,
        "achieved_grams": achieved,
        "target_grams": target_grams,
        "attainment_bp": attainment,
        "shortfall_grams": target_shortfall_grams(achieved, target_grams),
        "surplus_grams": target_surplus_grams(achieved, target_grams),
        "standing": target_standing(achieved, target_grams),
    }
