"""Production planning operations: feasibility and freeze.

Pure variance, capacity and forecast rules live in
:mod:`sortmark.planning_rules` and are re-exported here.
Multi-step operations (freezing a plan, reserving capacity,
approving a downtime window, completing a plan) run in one
transaction and move records only through their declared
status transitions, so a refused step leaves no half-frozen
plan behind. Reports live in
:mod:`sortmark.planning_reports`. This module plans and
compares; it never records a run or a shift.
"""

from __future__ import annotations

from sortmark.errors import ConflictError
from sortmark.planning_rules import breach_threshold_bp as breach_threshold_bp
from sortmark.planning_rules import coverage_bp as coverage_bp
from sortmark.planning_rules import dates_overlap as dates_overlap
from sortmark.planning_rules import effective_capacity_kg as effective_capacity_kg
from sortmark.planning_rules import forecast_bias_bp as forecast_bias_bp
from sortmark.planning_rules import forecast_error_bp as forecast_error_bp
from sortmark.planning_rules import freeze_horizon as freeze_horizon
from sortmark.planning_rules import headroom_kg as headroom_kg
from sortmark.planning_rules import is_within_freeze as is_within_freeze
from sortmark.planning_rules import mape_bp as mape_bp
from sortmark.planning_rules import mean_bias_bp as mean_bias_bp
from sortmark.planning_rules import required_minutes as required_minutes
from sortmark.planning_rules import shortage_kg as shortage_kg
from sortmark.planning_rules import utilisation_bp as utilisation_bp
from sortmark.planning_rules import variance_bp as variance_bp
from sortmark.planning_rules import variance_kg as variance_kg
from sortmark.records import get_record, list_all_records, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record, update_record
from sortmark.validation import require_date as _require_date

LIVE_PLAN_LINE_STATUSES = ("planned", "scheduled", "in_progress", "completed")
LIVE_RESERVATION_STATUSES = ("held", "confirmed")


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
    capacities_by_line = {
        line_id: list_all_records(store, registry, "line-capacity", filters={"line_id": line_id})
        for line_id in by_line
    }
    line_codes = {
        line_id: str(get_record(store, registry, "line", line_id)["code"]) for line_id in by_line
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
