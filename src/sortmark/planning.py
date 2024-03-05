"""Production planning: feasibility, freeze, reservations, variance.

Every figure is exact integer arithmetic through
:mod:`sortmark.money`, rounded half-up once where a rate is
stored, and floored where a reported rate must never overstate
performance. Multi-step operations (freezing a plan, reserving
capacity, approving a downtime window, completing a plan) run in
one transaction and move records only through their declared
status transitions, so a refused step leaves no half-frozen plan
behind. Reports live in :mod:`sortmark.planning_reports`. This
module plans and compares; it never records a run or a shift.
"""

from __future__ import annotations

from fractions import Fraction

from sortmark.errors import ConflictError, ValidationError
from sortmark.money import BP_WHOLE, div_half_up, ratio_bp
from sortmark.money import require_non_negative as _require_non_negative
from sortmark.records import get_record, list_all_records, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record, update_record
from sortmark.validation import add_days
from sortmark.validation import require_date as _require_date

LIVE_PLAN_LINE_STATUSES = ("planned", "scheduled", "in_progress", "completed")
LIVE_RESERVATION_STATUSES = ("held", "confirmed")


def variance_kg(planned_kg: int, actual_kg: int) -> int:
    """Signed plan-versus-actual difference: actual minus planned."""
    _require_non_negative("planned_kg", planned_kg)
    _require_non_negative("actual_kg", actual_kg)
    return actual_kg - planned_kg


def variance_bp(planned_kg: int, actual_kg: int) -> int:
    """Signed variance in basis points of plan, half-up once.

    Unplanned production against a zero plan reports a full
    10000 bp rather than dividing by zero, so it always breaches
    any sane variance threshold; zero against zero is zero.
    """
    diff = variance_kg(planned_kg, actual_kg)
    if planned_kg == 0:
        return BP_WHOLE if actual_kg > 0 else 0
    return div_half_up(diff * BP_WHOLE, planned_kg)


def utilisation_bp(planned_kg: int, effective_capacity_kg: int) -> int:
    """Planned share of effective capacity in bp, floored.

    Flooring is deliberate: utilisation never overstates how full
    a line is. Over-planning reports above 10000 bp, not clamped,
    so feasibility checks can see the true overload.
    """
    return ratio_bp(planned_kg, effective_capacity_kg)


def effective_capacity_kg(capacity_kg: int, available_minutes: int, downtime_minutes: int) -> int:
    """Capacity left after planned downtime, half-up once.

    ``capacity_kg`` is the nameplate for ``available_minutes``;
    downtime removes its exact minute share. Downtime beyond the
    available minutes is a contradiction, not a negative capacity.
    """
    _require_non_negative("capacity_kg", capacity_kg)
    _require_non_negative("available_minutes", available_minutes)
    _require_non_negative("downtime_minutes", downtime_minutes)
    if available_minutes == 0:
        if downtime_minutes > 0:
            raise ValidationError("downtime_minutes exceeds available_minutes")
        return 0
    if downtime_minutes > available_minutes:
        raise ValidationError("downtime_minutes exceeds available_minutes")
    productive = available_minutes - downtime_minutes
    return div_half_up(capacity_kg * productive, available_minutes)


def forecast_error_bp(forecast_kg: int, actual_kg: int) -> int:
    """Absolute percentage error of one forecast, in bp, half-up."""
    _require_non_negative("forecast_kg", forecast_kg)
    _require_non_negative("actual_kg", actual_kg)
    if forecast_kg == 0:
        return BP_WHOLE if actual_kg > 0 else 0
    return div_half_up(abs(actual_kg - forecast_kg) * BP_WHOLE, forecast_kg)


def forecast_bias_bp(forecast_kg: int, actual_kg: int) -> int:
    """Signed forecast error in bp: positive means under-forecast."""
    _require_non_negative("forecast_kg", forecast_kg)
    _require_non_negative("actual_kg", actual_kg)
    if forecast_kg == 0:
        return BP_WHOLE if actual_kg > 0 else 0
    return div_half_up((actual_kg - forecast_kg) * BP_WHOLE, forecast_kg)


def _exact_mean_bp(terms: list[Fraction]) -> int:
    if not terms:
        raise ValidationError("at least one forecast period is required")
    mean = sum(terms, Fraction(0)) / len(terms) * BP_WHOLE
    return div_half_up(mean.numerator, mean.denominator)


def mape_bp(pairs: list[tuple[int, int]]) -> int:
    """Exact mean absolute percentage error in bp over periods.

    Each period contributes ``|actual - forecast| / forecast`` as
    an exact fraction; the mean is rounded half-up once at the
    end, never per period, so no rounding error accumulates. A
    zero forecast has no defined percentage error and is refused
    rather than silently dropped from the mean.
    """
    terms: list[Fraction] = []
    for forecast_kg, actual_kg in pairs:
        _require_non_negative("forecast_kg", forecast_kg)
        _require_non_negative("actual_kg", actual_kg)
        if forecast_kg == 0:
            raise ValidationError("MAPE is undefined for a zero forecast")
        terms.append(Fraction(abs(actual_kg - forecast_kg), forecast_kg))
    return _exact_mean_bp(terms)


def mean_bias_bp(pairs: list[tuple[int, int]]) -> int:
    """Exact signed mean percentage error in bp; see :func:`mape_bp`."""
    terms: list[Fraction] = []
    for forecast_kg, actual_kg in pairs:
        _require_non_negative("forecast_kg", forecast_kg)
        _require_non_negative("actual_kg", actual_kg)
        if forecast_kg == 0:
            raise ValidationError("bias is undefined for a zero forecast")
        terms.append(Fraction(actual_kg - forecast_kg, forecast_kg))
    return _exact_mean_bp(terms)


def coverage_bp(available_kg: int, committed_kg: int) -> int:
    """Available feedstock as bp of committed demand, floored.

    Below 10000 bp the plan promises more material than is
    available; the shortfall itself is :func:`shortage_kg`.
    """
    return ratio_bp(available_kg, committed_kg)


def shortage_kg(available_kg: int, committed_kg: int) -> int:
    """Kilograms committed beyond availability, floored at zero."""
    _require_non_negative("available_kg", available_kg)
    _require_non_negative("committed_kg", committed_kg)
    return max(0, committed_kg - available_kg)


def required_minutes(planned_kg: int, capacity_kg_per_hour: int) -> int:
    """Minutes a line needs for ``planned_kg`` at its rated rate.

    Rounded up, never down: a plan that needs 61 minutes does
    not fit a 60-minute reservation because of rounding.
    """
    _require_non_negative("planned_kg", planned_kg)
    if isinstance(capacity_kg_per_hour, bool) or not isinstance(capacity_kg_per_hour, int):
        raise ValidationError("capacity_kg_per_hour must be an integer")
    if capacity_kg_per_hour <= 0:
        raise ValidationError("capacity_kg_per_hour must be positive")
    return -(-planned_kg * 60 // capacity_kg_per_hour)


def dates_overlap(a_starts: str, a_ends: str, b_starts: str, b_ends: str) -> bool:
    """Inclusive date-range overlap; touching end/start overlaps."""
    for field, value in (
        ("a_starts", a_starts),
        ("a_ends", a_ends),
        ("b_starts", b_starts),
        ("b_ends", b_ends),
    ):
        _require_date(field, value)
    if a_ends < a_starts or b_ends < b_starts:
        raise ValidationError("ends_on must not be before starts_on")
    return a_starts <= b_ends and b_starts <= a_ends


def freeze_horizon(frozen_on: str, freeze_days: int) -> str:
    """Last date inside the freeze window starting ``frozen_on``.

    The window covers ``freeze_days`` whole days from the freeze
    date inclusive, so a two-day freeze on Monday locks Monday
    and Tuesday; plan lines starting inside it may not change.
    """
    _require_date("frozen_on", frozen_on)
    _require_non_negative("freeze_days", freeze_days)
    if freeze_days == 0:
        return add_days("frozen_on", frozen_on, -1)
    return add_days("frozen_on", frozen_on, freeze_days - 1)


def is_within_freeze(frozen_on: str, freeze_days: int, target_on: str) -> bool:
    """Whether ``target_on`` falls inside the freeze window."""
    _require_date("target_on", target_on)
    if freeze_days == 0:
        _require_date("frozen_on", frozen_on)
        return False
    return frozen_on <= target_on <= freeze_horizon(frozen_on, freeze_days)


def headroom_kg(effective_capacity_kg_value: int, planned_kg: int) -> int:
    """Signed capacity headroom: negative means over-planned."""
    _require_non_negative("effective_capacity_kg", effective_capacity_kg_value)
    _require_non_negative("planned_kg", planned_kg)
    return effective_capacity_kg_value - planned_kg


def breach_threshold_bp(variance_value_bp: int, threshold_bp: int) -> bool:
    """Whether a signed variance breaches a symmetric threshold."""
    if isinstance(variance_value_bp, bool) or not isinstance(variance_value_bp, int):
        raise ValidationError("variance_bp must be an integer")
    _require_non_negative("threshold_bp", threshold_bp)
    if threshold_bp > BP_WHOLE:
        raise ValidationError("threshold_bp must be between 0 and 10000")
    return abs(variance_value_bp) >= threshold_bp and variance_value_bp != 0


def _plan_lines(store: Store, registry: SpecRegistry, plan_id: int) -> list[dict[str, object]]:
    rows = list_all_records(store, registry, "plan-line", filters={"plan_id": plan_id})
    return [row for row in rows if str(row["status"]) in LIVE_PLAN_LINE_STATUSES]


def _overlapping(
    rows: list[dict[str, object]], starts_on: str, ends_on: str
) -> list[dict[str, object]]:
    return [
        row
        for row in rows
        if dates_overlap(str(row["starts_on"]), str(row["ends_on"]), starts_on, ends_on)
    ]


def refresh_line_capacity(
    store: Store, registry: SpecRegistry, capacity_id: int, *, actor: str = "cli"
) -> dict[str, object]:
    """Recompute effective capacity, planned kg and utilisation.

    Planned kilograms are the live plan lines on the same sorting
    line whose dates overlap the capacity period; cancelled plan
    lines no longer load the line.
    """
    capacity = get_record(store, registry, "line-capacity", capacity_id)
    effective = effective_capacity_kg(
        row_int(capacity, "capacity_kg"),
        row_int(capacity, "available_minutes"),
        row_int(capacity, "downtime_minutes"),
    )
    lines = list_all_records(
        store, registry, "plan-line", filters={"line_id": row_int(capacity, "line_id")}
    )
    live = [row for row in lines if str(row["status"]) in LIVE_PLAN_LINE_STATUSES]
    planned = sum(
        row_int(row, "planned_kg")
        for row in _overlapping(live, str(capacity["starts_on"]), str(capacity["ends_on"]))
    )
    return update_record(
        store,
        registry,
        "line-capacity",
        capacity_id,
        {
            "effective_capacity_kg": effective,
            "planned_kg": planned,
            "utilisation_bp": utilisation_bp(planned, effective),
        },
        actor=actor,
    )


def refresh_plan_totals(
    store: Store, registry: SpecRegistry, plan_id: int, *, actor: str = "cli"
) -> dict[str, object]:
    """Store live plan-line planned/actual totals on the plan."""
    lines = _plan_lines(store, registry, plan_id)
    return update_record(
        store,
        registry,
        "production-plan",
        plan_id,
        {
            "planned_kg": sum(row_int(row, "planned_kg") for row in lines),
            "actual_kg": sum(row_int(row, "actual_kg") for row in lines),
        },
        actor=actor,
    )


def _capacity_blockers(
    store: Store,
    registry: SpecRegistry,
    plan: dict[str, object],
    lines: list[dict[str, object]],
) -> list[str]:
    blockers: list[str] = []
    by_line: dict[int, int] = {}
    for row in lines:
        line_id = row_int(row, "line_id")
        by_line[line_id] = by_line.get(line_id, 0) + row_int(row, "planned_kg")
    capacities_by_line: dict[int, list[dict[str, object]]] = {}
    for capacity in list_all_records(store, registry, "line-capacity"):
        capacities_by_line.setdefault(row_int(capacity, "line_id"), []).append(capacity)
    line_codes = {
        row_int(line, "id"): str(line["code"]) for line in list_all_records(store, registry, "line")
    }
    for line_id in sorted(by_line):
        capacities = capacities_by_line.get(line_id, [])
        usable = [
            row
            for row in _overlapping(capacities, str(plan["starts_on"]), str(plan["ends_on"]))
            if str(row["status"]) in ("draft", "confirmed")
        ]
        if not usable:
            blockers.append(f"line {line_codes[line_id]} has no capacity for the plan period")
            continue
        effective = sum(
            effective_capacity_kg(
                row_int(row, "capacity_kg"),
                row_int(row, "available_minutes"),
                row_int(row, "downtime_minutes"),
            )
            for row in usable
        )
        if by_line[line_id] > effective:
            blockers.append(
                f"line {line_codes[line_id]} planned {by_line[line_id]} kg "
                f"exceeds effective capacity {effective} kg"
            )
    return blockers


def _material_blockers(
    store: Store,
    registry: SpecRegistry,
    plan: dict[str, object],
    lines: list[dict[str, object]],
) -> list[str]:
    blockers: list[str] = []
    by_material: dict[int, int] = {}
    for row in lines:
        material_id = row_int(row, "material_id")
        by_material[material_id] = by_material.get(material_id, 0) + row_int(row, "planned_kg")
    availability_by_material: dict[int, list[dict[str, object]]] = {}
    for availability in list_all_records(store, registry, "material-availability"):
        key = row_int(availability, "material_id")
        availability_by_material.setdefault(key, []).append(availability)
    material_codes = {
        row_int(material, "id"): str(material["code"])
        for material in list_all_records(store, registry, "material")
    }
    for material_id in sorted(by_material):
        rows = availability_by_material.get(material_id, [])
        usable = [
            row
            for row in _overlapping(rows, str(plan["starts_on"]), str(plan["ends_on"]))
            if str(row["status"]) in ("draft", "confirmed")
            and row_int(row, "facility_id") == row_int(plan, "facility_id")
        ]
        if not usable:
            blockers.append(
                f"material {material_codes[material_id]} has no availability for the plan period"
            )
            continue
        free = sum(
            max(0, row_int(row, "available_kg") - row_int(row, "committed_kg")) for row in usable
        )
        if by_material[material_id] > free:
            blockers.append(
                f"material {material_codes[material_id]} planned {by_material[material_id]} kg "
                f"exceeds available {free} kg"
            )
    return blockers


def plan_blockers(store: Store, registry: SpecRegistry, plan_id: int) -> tuple[str, ...]:
    """Reasons a draft plan may not freeze, in a stable order.

    A feasible plan has live lines inside its horizon, fits the
    effective capacity of every sorting line it loads, and does
    not promise more of any material than availability leaves
    free after existing commitments.
    """
    plan = get_record(store, registry, "production-plan", plan_id)
    blockers: list[str] = []
    if str(plan["status"]) != "draft":
        blockers.append(f"plan {plan['code']} is {plan['status']}, not draft")
    if str(plan["ends_on"]) < str(plan["starts_on"]):
        blockers.append(f"plan {plan['code']} ends before it starts")
    lines = _plan_lines(store, registry, plan_id)
    if not lines:
        blockers.append(f"plan {plan['code']} has no live plan lines")
        return tuple(blockers)
    for row in lines:
        if str(row["starts_on"]) < str(plan["starts_on"]) or str(row["ends_on"]) > str(
            plan["ends_on"]
        ):
            blockers.append(f"plan line {row['code']} falls outside the plan horizon")
        if row_int(row, "planned_kg") <= 0:
            blockers.append(f"plan line {row['code']} plans no kilograms")
    blockers.extend(_capacity_blockers(store, registry, plan, lines))
    blockers.extend(_material_blockers(store, registry, plan, lines))
    return tuple(blockers)


def freeze_plan(
    store: Store,
    registry: SpecRegistry,
    plan_id: int,
    *,
    frozen_on: str,
    actor: str = "cli",
) -> dict[str, object]:
    """Freeze a feasible draft plan and confirm its reservations.

    One transaction: totals refresh, planned lines move to
    scheduled, held reservations for those lines confirm, and
    the plan moves draft to frozen with its freeze date. Any
    blocker refuses the whole freeze before anything moves.
    """
    _require_date("frozen_on", frozen_on)
    with store.transaction():
        blockers = plan_blockers(store, registry, plan_id)
        if blockers:
            raise ConflictError("; ".join(blockers))
        refresh_plan_totals(store, registry, plan_id, actor=actor)
        for row in _plan_lines(store, registry, plan_id):
            if str(row["status"]) == "planned":
                transition_record(
                    store, registry, "plan-line", row_int(row, "id"), "scheduled", actor=actor
                )
            reservations = list_all_records(
                store,
                registry,
                "capacity-reservation",
                filters={"plan_line_id": row_int(row, "id")},
            )
            for reservation in reservations:
                if str(reservation["status"]) == "held":
                    transition_record(
                        store,
                        registry,
                        "capacity-reservation",
                        row_int(reservation, "id"),
                        "confirmed",
                        actor=actor,
                    )
        update_record(
            store, registry, "production-plan", plan_id, {"frozen_on": frozen_on}, actor=actor
        )
        return transition_record(store, registry, "production-plan", plan_id, "frozen", actor=actor)


def assert_plan_line_editable(
    store: Store, registry: SpecRegistry, plan_line_id: int, *, on_date: str
) -> dict[str, object]:
    """Refuse changes to a plan line inside its plan freeze window.

    Rolling plans replan freely beyond the horizon, but a frozen
    or active plan locks lines starting within ``freeze_days``
    of the freeze date, judged on ``on_date`` as today.
    """
    _require_date("on_date", on_date)
    line = get_record(store, registry, "plan-line", plan_line_id)
    plan = get_record(store, registry, "production-plan", row_int(line, "plan_id"))
    if str(plan["status"]) in ("completed", "cancelled"):
        raise ConflictError(f"plan {plan['code']} is {plan['status']}, not editable")
    frozen_on = str(plan["frozen_on"])
    if frozen_on and str(plan["status"]) in ("frozen", "active"):
        horizon = freeze_horizon(frozen_on, row_int(plan, "freeze_days"))
        if on_date <= horizon and str(line["starts_on"]) <= horizon:
            raise ConflictError(
                f"plan line {line['code']} starts {line['starts_on']} "
                f"inside the freeze window to {horizon}"
            )
    return line
