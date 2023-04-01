"""Sampling plans and events for inbound quality.

A sampling plan derives its sample count, sample size and interval
from the expected period tonnage band, then schedules sampling
events against loads and quality samples. Status only ever changes
through the transition engine, and every multi-step operation runs
in one transaction, so a failure part-way leaves no
half-activated plan behind.
"""

from __future__ import annotations

from datetime import date, timedelta

from sortmark.errors import ConflictError, ValidationError
from sortmark.money import require_non_negative
from sortmark.records import create_record, get_record
from sortmark.records import row_int as _int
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
