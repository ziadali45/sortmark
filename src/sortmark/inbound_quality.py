"""Inbound quality logic: scorecards, audits, appeals, sampling.

A supplier scorecard aggregates decided loads (accepted, processed
or rejected) for one party at one facility over a period: counts and
kilograms are exact sums, contamination is the kilogram-weighted
mean in basis points and acceptance is the accepted share of decided
loads, both rounded half-up exactly once through ``money``. A
contamination audit raises findings that move through their own
lifecycle; an audit cannot complete while a critical finding is
still open. A rejection appeal contests a rejected load: the fee is
priced from net weight plus a flat charge, and deciding the appeal
records the outcome and the exact fee reversal in cents. A sampling
plan derives its sample count, sample size and interval from the
expected period tonnage band, then schedules sampling events against
loads and quality samples.

Status only ever changes through the transition engine, and every
multi-step operation runs in one transaction, so a failure part-way
leaves no half-published scorecard, half-decided appeal or
half-activated plan behind.
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date, timedelta

from sortmark.errors import ConflictError, ValidationError
from sortmark.money import (
    BP_WHOLE,
    bp_share_cents,
    div_half_up,
    kg_value_cents,
    require_non_negative,
)
from sortmark.records import create_record, get_record
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record, update_record
from sortmark.validation import require_date

# (exclusive upper bound kg, samples per period, sample kg) bands.
SAMPLING_BANDS: tuple[tuple[int, int, int], ...] = (
    (10_000, 1, 25),
    (50_000, 2, 50),
    (200_000, 4, 50),
    (1_000_000, 8, 100),
)
TOP_BAND_SAMPLES = 16
TOP_BAND_SAMPLE_KG = 100

# (grade, max contamination bp, min acceptance bp), best first.
GRADE_BANDS: tuple[tuple[str, int, int], ...] = (
    ("a", 500, 9_500),
    ("b", 1_000, 9_000),
    ("c", 2_000, 8_000),
)


def weighted_contamination_bp(pairs: Iterable[tuple[int, int]]) -> int:
    """Kilogram-weighted mean contamination in basis points.

    Each pair is ``(net_kg, contamination_bp)``. The weighted sum is
    divided once, half-up, so the result is reproducible from the
    stored loads. No weight means no measurement: zero.
    """
    weighted = 0
    total_kg = 0
    for net_kg, contamination_bp in pairs:
        require_non_negative("net_kg", net_kg)
        if isinstance(contamination_bp, bool) or not 0 <= contamination_bp <= BP_WHOLE:
            raise ValidationError("contamination_bp must be between 0 and 10000")
        weighted += net_kg * contamination_bp
        total_kg += net_kg
    if total_kg == 0:
        return 0
    return div_half_up(weighted, total_kg)


def rate_bp(part: int, total: int) -> int:
    """Exact half-up basis-point rate; zero total reports zero."""
    require_non_negative("part", part)
    require_non_negative("total", total)
    if part > total:
        raise ValidationError(f"part ({part}) cannot exceed total ({total})")
    if total == 0:
        return 0
    return div_half_up(part * BP_WHOLE, total)


def acceptance_bp(accepted_count: int, decided_count: int) -> int:
    """Accepted share of decided loads in basis points, half-up."""
    return rate_bp(accepted_count, decided_count)


def rejection_bp(rejected_count: int, decided_count: int) -> int:
    """Rejected share of decided loads in basis points, half-up."""
    return rate_bp(rejected_count, decided_count)


def grade_for(contamination_bp: int, acceptance_rate_bp: int) -> str:
    """Scorecard grade from contamination and acceptance bands.

    Both measures must meet a band: a clean supplier who is often
    rejected for other reasons does not grade ``a``, and neither
    does an always-accepted supplier with dirty loads.
    """
    if isinstance(contamination_bp, bool) or not 0 <= contamination_bp <= BP_WHOLE:
        raise ValidationError("contamination_bp must be between 0 and 10000")
    if isinstance(acceptance_rate_bp, bool) or not 0 <= acceptance_rate_bp <= BP_WHOLE:
        raise ValidationError("acceptance_bp must be between 0 and 10000")
    for grade, max_contamination, min_acceptance in GRADE_BANDS:
        if contamination_bp <= max_contamination and acceptance_rate_bp >= min_acceptance:
            return grade
    return "d"


def classify_contamination(contamination_bp: int, target_bp: int, reject_bp: int) -> str:
    """Where a reading sits against a material's target/reject limits."""
    for name, value in (
        ("contamination_bp", contamination_bp),
        ("target_bp", target_bp),
        ("reject_bp", reject_bp),
    ):
        if isinstance(value, bool) or not 0 <= value <= BP_WHOLE:
            raise ValidationError(f"{name} must be between 0 and 10000")
    if target_bp > reject_bp:
        raise ValidationError(f"target_bp ({target_bp}) cannot exceed reject_bp ({reject_bp})")
    if contamination_bp > reject_bp:
        return "above_reject"
    if contamination_bp > target_bp:
        return "above_target"
    return "within_target"


def sampling_band(expected_period_kg: int) -> tuple[int, int]:
    """``(samples_per_period, sample_kg)`` for an expected tonnage.

    Bands step up at 10, 50, 200 and 1000 tonnes per period. Zero
    expected tonnage needs no sampling at all; any positive tonnage
    gets at least one sample, so a small supplier is never unjudged.
    """
    require_non_negative("expected_period_kg", expected_period_kg)
    if expected_period_kg == 0:
        return (0, 0)
    for upper_kg, samples, sample_kg in SAMPLING_BANDS:
        if expected_period_kg < upper_kg:
            return (samples, sample_kg)
    return (TOP_BAND_SAMPLES, TOP_BAND_SAMPLE_KG)


def required_samples(expected_period_kg: int) -> int:
    """Samples required in a period at the expected tonnage."""
    return sampling_band(expected_period_kg)[0]


def sample_size_kg(expected_period_kg: int) -> int:
    """Kilograms per sample at the expected tonnage."""
    return sampling_band(expected_period_kg)[1]


def sampling_interval_days(period_days: int, samples_per_period: int) -> int:
    """Even spacing of samples across a period, in whole days.

    Floored, so the last sample still falls inside the period, and
    never below one day however many samples are required.
    """
    if isinstance(period_days, bool) or not isinstance(period_days, int) or period_days < 1:
        raise ValidationError("period_days must be a positive integer")
    require_non_negative("samples_per_period", samples_per_period)
    if samples_per_period == 0:
        return 0
    return max(1, period_days // samples_per_period)


def sampling_due_dates(start_on: str, interval_days: int, count: int) -> list[str]:
    """ISO due dates for ``count`` samples spaced ``interval_days``."""
    require_non_negative("count", count)
    if count == 0:
        return []
    if isinstance(interval_days, bool) or not isinstance(interval_days, int) or interval_days < 1:
        raise ValidationError("interval_days must be a positive integer")
    try:
        start = date.fromisoformat(start_on)
    except ValueError:
        raise ValidationError("start_on must be an ISO date (YYYY-MM-DD)") from None
    return [(start + timedelta(days=interval_days * index)).isoformat() for index in range(count)]


def rejection_fee_cents(net_kg: int, fee_cents_per_tonne: int, flat_fee_cents: int) -> int:
    """Fee charged for a rejected load: weight charge plus flat fee."""
    require_non_negative("flat_fee_cents", flat_fee_cents)
    return kg_value_cents(net_kg, fee_cents_per_tonne) + flat_fee_cents


def reversal_for(fee_cents: int, outcome: str, reversal_bp: int = 0) -> tuple[int, int]:
    """``(reversal_cents, effective_reversal_bp)`` for an outcome.

    Upheld reverses nothing, overturned reverses the whole fee and
    partial reverses a basis-point share rounded half-up. A partial
    share must be strictly between 0 and 10000: the endpoints are
    the other two outcomes and must be recorded as such.
    """
    require_non_negative("fee_cents", fee_cents)
    if outcome == "upheld":
        return (0, 0)
    if outcome == "overturned":
        return (fee_cents, BP_WHOLE)
    if outcome == "partial":
        if isinstance(reversal_bp, bool) or not 1 <= reversal_bp <= BP_WHOLE - 1:
            raise ValidationError("reversal_bp must be between 1 and 9999 for a partial outcome")
        return (bp_share_cents(fee_cents, reversal_bp), reversal_bp)
    raise ValidationError(f"outcome must be upheld, overturned or partial, not {outcome}")


def _int(row: dict[str, object], key: str) -> int:
    return int(str(row[key]))


def _check_date_order(start_field: str, start: str, end_field: str, end: str) -> None:
    require_date(start_field, start)
    require_date(end_field, end)
    if end < start:
        raise ValidationError(f"{end_field} ({end}) is before {start_field} ({start})")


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
    _check_date_order("period_start", period_start, "period_end", period_end)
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
        "grade": grade_for(contamination, acceptance) if loads else "ungraded",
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


def start_audit(
    store: Store, registry: SpecRegistry, audit_id: int, *, on_date: str, actor: str = "cli"
) -> dict[str, object]:
    """Start a scheduled audit, stamping the start date atomically."""
    require_date("on_date", on_date)
    with store.transaction():
        transition_record(
            store, registry, "contamination-audit", audit_id, "in_progress", actor=actor
        )
        return update_record(
            store, registry, "contamination-audit", audit_id, {"started_on": on_date}, actor=actor
        )


def complete_audit(
    store: Store, registry: SpecRegistry, audit_id: int, *, on_date: str, actor: str = "cli"
) -> dict[str, object]:
    """Complete an audit once no critical finding is still open.

    Finding and distinct-sample counts are stamped from the findings
    themselves in the same transaction as the status change, so the
    completed audit always agrees with its findings.
    """
    audit = get_record(store, registry, "contamination-audit", audit_id)
    started_on = str(audit["started_on"])
    if started_on:
        _check_date_order("started_on", started_on, "on_date", on_date)
    else:
        require_date("on_date", on_date)
    with store.transaction():
        open_critical = int(
            str(
                store.scalar(
                    "SELECT COUNT(*) FROM audit_findings WHERE audit_id = ? "
                    "AND severity = 'critical' AND status NOT IN ('verified', 'closed')",
                    (audit_id,),
                )
            )
        )
        if open_critical:
            raise ConflictError(
                f"audit {audit['code']} has {open_critical} open critical finding(s)"
            )
        counts = store.query_one(
            "SELECT COUNT(*) AS findings, COUNT(DISTINCT sample_id) AS samples "
            "FROM audit_findings WHERE audit_id = ?",
            (audit_id,),
        )
        transition_record(
            store, registry, "contamination-audit", audit_id, "completed", actor=actor
        )
        return update_record(
            store,
            registry,
            "contamination-audit",
            audit_id,
            {
                "completed_on": on_date,
                "finding_count": _int(counts or {}, "findings"),
                "sample_count": _int(counts or {}, "samples"),
            },
            actor=actor,
        )


def cancel_audit(
    store: Store, registry: SpecRegistry, audit_id: int, *, actor: str = "cli"
) -> dict[str, object]:
    """Cancel a scheduled or in-progress audit."""
    return transition_record(
        store, registry, "contamination-audit", audit_id, "cancelled", actor=actor
    )


def raise_finding(
    store: Store, registry: SpecRegistry, values: dict[str, object], *, actor: str = "cli"
) -> dict[str, object]:
    """Raise a finding on an in-progress audit.

    A referenced load or sample must belong to the audited facility,
    so a finding cannot point at another site's material. The
    audit's finding count is refreshed in the same transaction.
    """
    audit = get_record(store, registry, "contamination-audit", int(str(values.get("audit_id", 0))))
    if audit["status"] != "in_progress":
        raise ConflictError(f"audit {audit['code']} is {audit['status']}, not in_progress")
    for key, entity in (("load_id", "load"), ("sample_id", "sample")):
        if values.get(key) is not None:
            record = get_record(store, registry, entity, int(str(values[key])))
            if record["facility_id"] != audit["facility_id"]:
                raise ValidationError(f"{key} belongs to a different facility than the audit")
    with store.transaction():
        finding = create_record(store, registry, "audit-finding", values, actor=actor)
        total = int(
            str(
                store.scalar(
                    "SELECT COUNT(*) FROM audit_findings WHERE audit_id = ?", (audit["id"],)
                )
            )
        )
        update_record(
            store,
            registry,
            "contamination-audit",
            int(str(audit["id"])),
            {"finding_count": total},
            actor=actor,
        )
        return finding


def acknowledge_finding(
    store: Store, registry: SpecRegistry, finding_id: int, *, actor: str = "cli"
) -> dict[str, object]:
    """Acknowledge an open or escalated finding."""
    return transition_record(
        store, registry, "audit-finding", finding_id, "acknowledged", actor=actor
    )


def escalate_finding(
    store: Store, registry: SpecRegistry, finding_id: int, *, actor: str = "cli"
) -> dict[str, object]:
    """Escalate an open or acknowledged finding."""
    return transition_record(store, registry, "audit-finding", finding_id, "escalated", actor=actor)


def correct_finding(
    store: Store,
    registry: SpecRegistry,
    finding_id: int,
    *,
    corrective_action: str,
    actor: str = "cli",
) -> dict[str, object]:
    """Record the corrective action and mark the finding corrected."""
    if not corrective_action.strip():
        raise ValidationError("corrective_action must be a non-empty string")
    with store.transaction():
        transition_record(store, registry, "audit-finding", finding_id, "corrected", actor=actor)
        return update_record(
            store,
            registry,
            "audit-finding",
            finding_id,
            {"corrective_action": corrective_action},
            actor=actor,
        )


def verify_finding(
    store: Store, registry: SpecRegistry, finding_id: int, *, actor: str = "cli"
) -> dict[str, object]:
    """Verify a corrected finding; it can then be closed."""
    return transition_record(store, registry, "audit-finding", finding_id, "verified", actor=actor)


def close_finding(
    store: Store, registry: SpecRegistry, finding_id: int, *, on_date: str, actor: str = "cli"
) -> dict[str, object]:
    """Close a verified finding, stamping the closure date."""
    require_date("on_date", on_date)
    with store.transaction():
        transition_record(store, registry, "audit-finding", finding_id, "closed", actor=actor)
        return update_record(
            store, registry, "audit-finding", finding_id, {"closed_on": on_date}, actor=actor
        )


def overdue_findings(store: Store, on_date: str) -> list[dict[str, object]]:
    """Unverified findings past their due date, oldest first."""
    require_date("on_date", on_date)
    return store.query(
        "SELECT f.*, a.code AS audit_code FROM audit_findings f "
        "JOIN contamination_audits a ON a.id = f.audit_id "
        "WHERE f.due_on < ? AND f.status NOT IN ('verified', 'closed') "
        "ORDER BY f.due_on, f.id",
        (on_date,),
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
    _check_date_order("arrived_on", str(load["arrived_on"]), "lodged_on", lodged_on)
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
    _check_date_order("lodged_on", str(appeal["lodged_on"]), "decided_on", decided_on)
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


def create_sampling_plan(
    store: Store, registry: SpecRegistry, values: dict[str, object], *, actor: str = "cli"
) -> dict[str, object]:
    """Create a draft sampling plan sized by its tonnage band.

    Sample count and sample kilograms come from the expected period
    tonnage band and the interval spreads them evenly across the
    period; callers cannot hand-pick a thinner plan than the band.
    """
    expected_kg = int(str(values.get("expected_period_kg", 0)))
    period_days = int(str(values.get("period_days", 30)))
    samples, sample_kg = sampling_band(expected_kg)
    prepared = {key: value for key, value in values.items() if value is not None}
    prepared["period_days"] = period_days
    prepared["samples_per_period"] = samples
    prepared["sample_kg"] = sample_kg
    prepared["interval_days"] = sampling_interval_days(period_days, samples)
    return create_record(store, registry, "sampling-plan", prepared, actor=actor)


def activate_sampling_plan(
    store: Store, registry: SpecRegistry, plan_id: int, *, actor: str = "cli"
) -> dict[str, object]:
    """Activate a draft plan, retiring the plan it replaces.

    Any other active plan for the same facility, material and party
    scope is retired in the same transaction, so sampling duty is
    never ambiguous — and a failed activation retires nothing.
    """
    plan = get_record(store, registry, "sampling-plan", plan_id)
    with store.transaction():
        others = store.query(
            "SELECT id FROM sampling_plans WHERE id != ? AND facility_id = ? "
            "AND material_id = ? AND party_id IS ? AND status = 'active'",
            (plan_id, plan["facility_id"], plan["material_id"], plan["party_id"]),
        )
        for other in others:
            transition_record(
                store, registry, "sampling-plan", _int(other, "id"), "retired", actor=actor
            )
        return transition_record(store, registry, "sampling-plan", plan_id, "active", actor=actor)


def schedule_sampling_events(
    store: Store,
    registry: SpecRegistry,
    plan_id: int,
    *,
    code_prefix: str,
    start_on: str,
    actor: str = "cli",
) -> list[dict[str, object]]:
    """Schedule a period of sampling events from an active plan."""
    plan = get_record(store, registry, "sampling-plan", plan_id)
    if plan["status"] != "active":
        raise ConflictError(f"sampling plan {plan['code']} is {plan['status']}, not active")
    samples = _int(plan, "samples_per_period")
    if samples == 0:
        raise ConflictError(f"sampling plan {plan['code']} requires no samples")
    due_dates = sampling_due_dates(start_on, _int(plan, "interval_days"), samples)
    events: list[dict[str, object]] = []
    with store.transaction():
        for index, due_on in enumerate(due_dates, start=1):
            events.append(
                create_record(
                    store,
                    registry,
                    "sampling-event",
                    {"code": f"{code_prefix}-{index:02d}", "plan_id": plan_id, "due_on": due_on},
                    actor=actor,
                )
            )
    return events


def assign_sampling_event(
    store: Store,
    registry: SpecRegistry,
    *,
    code: str,
    plan_id: int,
    due_on: str,
    load_id: int | None = None,
    actor: str = "cli",
) -> dict[str, object]:
    """Assign one sampling event, optionally against a specific load.

    The plan must be active and the load must match the plan's
    facility, material and party scope and meet its minimum load
    weight, so small or foreign loads cannot discharge the duty.
    """
    plan = get_record(store, registry, "sampling-plan", plan_id)
    if plan["status"] != "active":
        raise ConflictError(f"sampling plan {plan['code']} is {plan['status']}, not active")
    require_date("due_on", due_on)
    values: dict[str, object] = {"code": code, "plan_id": plan_id, "due_on": due_on}
    if load_id is not None:
        load = get_record(store, registry, "load", load_id)
        if load["facility_id"] != plan["facility_id"] or load["material_id"] != plan["material_id"]:
            raise ValidationError("load does not match the sampling plan facility/material")
        if plan["party_id"] is not None and load["party_id"] != plan["party_id"]:
            raise ValidationError("load does not match the sampling plan party")
        if _int(load, "net_kg") < _int(plan, "min_load_kg"):
            raise ValidationError(
                f"load net_kg ({load['net_kg']}) is below plan minimum {plan['min_load_kg']}"
            )
        values["load_id"] = load_id
    return create_record(store, registry, "sampling-event", values, actor=actor)


def collect_sampling_event(
    store: Store,
    registry: SpecRegistry,
    event_id: int,
    *,
    sample_id: int,
    collected_on: str,
    actor: str = "cli",
) -> dict[str, object]:
    """Collect a due event against a quality sample, atomically."""
    event = get_record(store, registry, "sampling-event", event_id)
    plan = get_record(store, registry, "sampling-plan", _int(event, "plan_id"))
    sample = get_record(store, registry, "sample", sample_id)
    if sample["facility_id"] != plan["facility_id"] or sample["material_id"] != plan["material_id"]:
        raise ValidationError("sample does not match the sampling plan facility/material")
    require_date("collected_on", collected_on)
    with store.transaction():
        transition_record(store, registry, "sampling-event", event_id, "collected", actor=actor)
        return update_record(
            store,
            registry,
            "sampling-event",
            event_id,
            {"sample_id": sample_id, "collected_on": collected_on},
            actor=actor,
        )


def verify_sampling_event(
    store: Store, registry: SpecRegistry, event_id: int, *, actor: str = "cli"
) -> dict[str, object]:
    """Verify a collected event once its sample is verified."""
    event = get_record(store, registry, "sampling-event", event_id)
    if event["sample_id"] is None:
        raise ConflictError(f"sampling event {event['code']} has no sample to verify")
    sample = get_record(store, registry, "sample", int(str(event["sample_id"])))
    if sample["status"] != "verified":
        raise ConflictError(f"sample {sample['code']} is {sample['status']}, not verified")
    return transition_record(store, registry, "sampling-event", event_id, "verified", actor=actor)


def waive_sampling_event(
    store: Store, registry: SpecRegistry, event_id: int, *, actor: str = "cli"
) -> dict[str, object]:
    """Waive a due, collected or missed sampling event."""
    return transition_record(store, registry, "sampling-event", event_id, "waived", actor=actor)


def sweep_missed_sampling_events(
    store: Store, registry: SpecRegistry, *, on_date: str, actor: str = "cli"
) -> int:
    """Mark every due event past its due date missed; return count."""
    require_date("on_date", on_date)
    overdue = store.query(
        "SELECT id FROM sampling_events WHERE status = 'due' AND due_on < ? ORDER BY id",
        (on_date,),
    )
    with store.transaction():
        for event in overdue:
            transition_record(
                store, registry, "sampling-event", _int(event, "id"), "missed", actor=actor
            )
    return len(overdue)
