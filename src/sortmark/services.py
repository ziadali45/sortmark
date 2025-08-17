"""Site services: schedule generation, visit scoring, credits, stock.

Every figure is exact integer arithmetic through
:mod:`sortmark.money`: scores are basis points rounded half-up once,
patrol coverage is floored so it never overstates, and a missed
visit's credit is a basis-point share of the visit fee in cents,
capped at the fee itself. Multi-step operations (generating due
visits, completing or missing a visit, loaning and returning keys,
issuing and returning uniforms) run in one transaction and move
records only through their declared status transitions, so a refused
step leaves no half-updated stock or copies-out count behind.
Reports and the overdue sweep live in
:mod:`sortmark.services_reports`.
"""

from __future__ import annotations

from datetime import timedelta

from sortmark.errors import ConflictError, ValidationError
from sortmark.money import require_non_negative as _require_non_negative
from sortmark.money import require_positive as _require_positive
from sortmark.records import create_record, get_record, list_all_records, row_int
from sortmark.services_scoring import MissedCredit as MissedCredit
from sortmark.services_scoring import days_overdue as days_overdue
from sortmark.services_scoring import inspection_grade as inspection_grade
from sortmark.services_scoring import inspection_score_bp as inspection_score_bp
from sortmark.services_scoring import missed_visit_credit as missed_visit_credit
from sortmark.services_scoring import patrol_coverage_bp as patrol_coverage_bp
from sortmark.services_scoring import visit_score_bp as visit_score_bp
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record, update_record
from sortmark.validation import parse_date, require_date


def due_dates(
    *,
    starts_on: str,
    frequency_days: int,
    through_on: str,
    ends_on: str = "",
) -> tuple[str, ...]:
    """Occurrence dates from ``starts_on`` stepping ``frequency_days``.

    The first occurrence is ``starts_on`` itself; later ones add whole
    frequency steps. Dates after ``through_on`` are excluded, and a
    non-empty ``ends_on`` caps the series inclusively. A ``through_on``
    before the start yields no dates rather than an error, so a
    generation run ahead of a schedule's start is a clean no-op.
    """
    start = parse_date("starts_on", starts_on)
    through = parse_date("through_on", through_on)
    _require_positive("frequency_days", frequency_days)
    end = parse_date("ends_on", ends_on) if ends_on else None
    if end is not None and end < start:
        raise ValidationError("ends_on must not be before starts_on")
    dates: list[str] = []
    current = start
    while current <= through and (end is None or current <= end):
        dates.append(current.isoformat())
        current += timedelta(days=frequency_days)
    return tuple(dates)


def next_due_after(*, starts_on: str, frequency_days: int, after_on: str, ends_on: str = "") -> str:
    """First occurrence strictly after ``after_on``, or "" past the end.

    Occurrences anchor on ``starts_on``: the answer is the smallest
    ``starts_on + k * frequency_days`` greater than ``after_on``,
    computed arithmetically rather than by stepping, and empty when
    that date falls beyond a non-empty ``ends_on``.
    """
    start = parse_date("starts_on", starts_on)
    after = parse_date("after_on", after_on)
    _require_positive("frequency_days", frequency_days)
    if after < start:
        candidate = start
    else:
        steps = (after - start).days // frequency_days + 1
        candidate = start + timedelta(days=steps * frequency_days)
    if ends_on and candidate > parse_date("ends_on", ends_on):
        return ""
    return candidate.isoformat()


def _schedule_visits(
    store: Store, registry: SpecRegistry, schedule_id: int
) -> list[dict[str, object]]:
    return list_all_records(store, registry, "service-visit", filters={"schedule_id": schedule_id})


def generate_due_visits(
    store: Store,
    registry: SpecRegistry,
    schedule_id: int,
    *,
    through_on: str,
    code_prefix: str,
    actor: str = "cli",
) -> dict[str, object]:
    """Create scheduled visits for every occurrence due by a date.

    Occurrences anchor on the schedule start and step by its
    frequency, capped inclusively by its end date. A due date that
    already has a visit in any status is skipped, so re-running a
    generation is idempotent. Visit codes are the prefix plus the
    due date (``CLN-20270105``); a code clash rolls the whole run
    back. ``next_due_on`` advances past ``through_on`` in the same
    transaction, and a schedule whose series has ended moves to
    ``ended``. Only an active schedule generates visits.
    """
    require_date("through_on", through_on)
    schedule = get_record(store, registry, "service-schedule", schedule_id)
    if str(schedule["status"]) != "active":
        raise ConflictError(
            f"service schedule {schedule['code']} is {schedule['status']}, not active"
        )
    occurrences = due_dates(
        starts_on=str(schedule["starts_on"]),
        frequency_days=row_int(schedule, "frequency_days"),
        through_on=through_on,
        ends_on=str(schedule["ends_on"]),
    )
    existing = {str(visit["due_on"]) for visit in _schedule_visits(store, registry, schedule_id)}
    created: list[dict[str, object]] = []
    with store.transaction():
        for due_on in occurrences:
            if due_on in existing:
                continue
            created.append(
                create_record(
                    store,
                    registry,
                    "service-visit",
                    {
                        "code": f"{code_prefix}-{due_on.replace('-', '')}",
                        "schedule_id": schedule_id,
                        "due_on": due_on,
                        "tasks_total": row_int(schedule, "tasks_per_visit"),
                    },
                    actor=actor,
                )
            )
        following = next_due_after(
            starts_on=str(schedule["starts_on"]),
            frequency_days=row_int(schedule, "frequency_days"),
            after_on=through_on,
            ends_on=str(schedule["ends_on"]),
        )
        if following:
            updated = update_record(
                store,
                registry,
                "service-schedule",
                schedule_id,
                {"next_due_on": following},
                actor=actor,
            )
        elif str(schedule["ends_on"]) and through_on >= str(schedule["ends_on"]):
            updated = transition_record(
                store, registry, "service-schedule", schedule_id, "ended", actor=actor
            )
        else:
            updated = schedule
    return {"schedule": updated, "visits": created, "created": len(created)}


def complete_visit(
    store: Store,
    registry: SpecRegistry,
    visit_id: int,
    *,
    visited_on: str,
    tasks_done: int,
    collected_kg: int = 0,
    actor: str = "cli",
) -> dict[str, object]:
    """Complete a scheduled visit and store its exact score.

    The score is the tasks share in basis points less the schedule's
    late penalty for days beyond grace. ``collected_kg`` records what
    an internal waste round lifted. A visit cannot be completed
    before its schedule starts, and tasks done cannot exceed the
    visit's task total.
    """
    require_date("visited_on", visited_on)
    _require_non_negative("collected_kg", collected_kg)
    visit = get_record(store, registry, "service-visit", visit_id)
    if str(visit["status"]) != "scheduled":
        raise ConflictError(f"service visit {visit['code']} is {visit['status']}, not scheduled")
    schedule = get_record(store, registry, "service-schedule", row_int(visit, "schedule_id"))
    if visited_on < str(schedule["starts_on"]):
        raise ConflictError(
            f"visit {visit['code']} cannot complete before schedule "
            f"{schedule['code']} starts {schedule['starts_on']}"
        )
    score = visit_score_bp(
        tasks_done=tasks_done,
        tasks_total=row_int(visit, "tasks_total"),
        days_late=days_overdue(str(visit["due_on"]), visited_on),
        grace_days=row_int(schedule, "grace_days"),
        late_penalty_bp_per_day=row_int(schedule, "late_penalty_bp_per_day"),
    )
    with store.transaction():
        update_record(
            store,
            registry,
            "service-visit",
            visit_id,
            {
                "visited_on": visited_on,
                "tasks_done": tasks_done,
                "collected_kg": collected_kg,
                "score_bp": score,
            },
            actor=actor,
        )
        return transition_record(
            store, registry, "service-visit", visit_id, "completed", actor=actor
        )


def mark_visit_missed(
    store: Store,
    registry: SpecRegistry,
    visit_id: int,
    *,
    on_date: str,
    actor: str = "cli",
) -> dict[str, object]:
    """Mark a scheduled visit missed and store its service credit.

    The visit must be past due plus the schedule's grace period; the
    credit is the flat rate plus the per-day rate for each chargeable
    day, capped at the visit fee, in exact cents.
    """
    require_date("on_date", on_date)
    visit = get_record(store, registry, "service-visit", visit_id)
    if str(visit["status"]) != "scheduled":
        raise ConflictError(f"service visit {visit['code']} is {visit['status']}, not scheduled")
    schedule = get_record(store, registry, "service-schedule", row_int(visit, "schedule_id"))
    overdue = days_overdue(str(visit["due_on"]), on_date)
    credit = missed_visit_credit(
        visit_fee_cents=row_int(schedule, "visit_fee_cents"),
        credit_rate_bp=row_int(schedule, "credit_rate_bp"),
        credit_per_day_bp=row_int(schedule, "credit_per_day_bp"),
        days_overdue=overdue,
        grace_days=row_int(schedule, "grace_days"),
    )
    if credit.chargeable_days == 0:
        raise ConflictError(f"visit {visit['code']} is not past due plus grace on {on_date}")
    with store.transaction():
        update_record(
            store,
            registry,
            "service-visit",
            visit_id,
            {"credit_cents": credit.amount_cents},
            actor=actor,
        )
        return transition_record(store, registry, "service-visit", visit_id, "missed", actor=actor)


def complete_patrol(
    store: Store,
    registry: SpecRegistry,
    patrol_id: int,
    *,
    checkpoints_hit: int,
    actor: str = "cli",
) -> dict[str, object]:
    """Complete a planned or in-progress patrol with exact coverage.

    Coverage is checkpoints hit over checkpoints total, floored in
    basis points. Hits cannot exceed the route total, and a route
    with no checkpoints cannot be scored.
    """
    patrol = get_record(store, registry, "security-patrol", patrol_id)
    if str(patrol["status"]) not in ("planned", "in_progress"):
        raise ConflictError(
            f"security patrol {patrol['code']} is {patrol['status']}, not completable"
        )
    coverage = patrol_coverage_bp(checkpoints_hit, row_int(patrol, "checkpoints_total"))
    with store.transaction():
        update_record(
            store,
            registry,
            "security-patrol",
            patrol_id,
            {"checkpoints_hit": checkpoints_hit, "coverage_bp": coverage},
            actor=actor,
        )
        return transition_record(
            store, registry, "security-patrol", patrol_id, "completed", actor=actor
        )


def complete_inspection(
    store: Store,
    registry: SpecRegistry,
    inspection_id: int,
    *,
    checks_passed: int,
    actor: str = "cli",
) -> dict[str, object]:
    """Complete a planned facility inspection and store its score.

    The score is checks passed over checks total in basis points,
    half-up; the letter grade derives from the stored score through
    :func:`inspection_grade` rather than being stored twice.
    """
    inspection = get_record(store, registry, "facility-inspection", inspection_id)
    if str(inspection["status"]) != "planned":
        raise ConflictError(
            f"facility inspection {inspection['code']} is {inspection['status']}, not planned"
        )
    score = inspection_score_bp(checks_passed, row_int(inspection, "checks_total"))
    with store.transaction():
        update_record(
            store,
            registry,
            "facility-inspection",
            inspection_id,
            {"checks_passed": checks_passed, "score_bp": score},
            actor=actor,
        )
        return transition_record(
            store, registry, "facility-inspection", inspection_id, "completed", actor=actor
        )
