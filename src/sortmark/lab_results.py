"""Lab result recording, verification and sample reporting.

Split from :mod:`sortmark.lab`, which re-exports these names.
Every operation runs in one transaction and moves status only
through the spec transitions.
"""

from __future__ import annotations

from sortmark.errors import ConflictError, ValidationError
from sortmark.lab_verdicts import judge_result
from sortmark.money import require_non_negative as _require_non_negative
from sortmark.records import create_record, get_record, list_all_records, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record, update_record
from sortmark.validation import require_date


def sample_tests(store: Store, registry: SpecRegistry, sample_id: int) -> list[dict[str, object]]:
    """Every lab test queued against one sample, in id order."""
    get_record(store, registry, "lab-sample", sample_id)
    return list_all_records(store, registry, "lab-test", filters={"sample_id": sample_id})


def record_result(
    store: Store,
    registry: SpecRegistry,
    test_id: int,
    *,
    code: str,
    measured_value: int,
    recorded_on: str,
    actor: str = "cli",
) -> dict[str, object]:
    """Record a running test's result, judged against its limit.

    The limit, tolerance, direction and unit are snapshotted from
    the spec limit onto the result, so superseding the limit later
    never rewrites history. A test without a contractual limit
    records a pass with zero deviation: it measured, it did not
    judge. Result creation and test completion are one transaction.
    """
    test = get_record(store, registry, "lab-test", test_id)
    if test["status"] != "running":
        raise ConflictError(f"lab test {test['code']} is {test['status']}, not running")
    require_date("recorded_on", recorded_on)
    if recorded_on < str(test["started_on"]):
        raise ValidationError("recorded_on is before started_on")
    _require_non_negative("measured_value", measured_value)
    limit_value = measured_value
    tolerance = 0
    direction = "max"
    unit = "bp"
    if test["spec_limit_id"] is not None:
        limit = get_record(store, registry, "spec-limit", row_int(test, "spec_limit_id"))
        limit_value = row_int(limit, "limit_value")
        tolerance = row_int(limit, "tolerance_value")
        direction = str(limit["direction"])
        unit = str(limit["unit"])
    judged = judge_result(measured_value, limit_value, direction=direction, tolerance=tolerance)
    with store.transaction():
        result = create_record(
            store,
            registry,
            "test-result",
            {
                "code": code,
                "test_id": test_id,
                "sample_id": row_int(test, "sample_id"),
                "parameter": test["parameter"],
                "unit": unit,
                "measured_value": measured_value,
                "limit_value": limit_value,
                "deviation_value": judged.deviation_value,
                "deviation_bp": judged.deviation_bp,
                "verdict": judged.verdict,
                "recorded_on": recorded_on,
            },
            actor=actor,
        )
        update_record(
            store, registry, "lab-test", test_id, {"completed_on": recorded_on}, actor=actor
        )
        transition_record(store, registry, "lab-test", test_id, "completed", actor=actor)
        return result


def verify_result(
    store: Store, registry: SpecRegistry, result_id: int, *, actor: str = "cli"
) -> dict[str, object]:
    """Verify a recorded result; only verified results certify."""
    return transition_record(store, registry, "test-result", result_id, "verified", actor=actor)


def report_sample(
    store: Store,
    registry: SpecRegistry,
    sample_id: int,
    *,
    reported_on: str,
    actor: str = "cli",
) -> dict[str, object]:
    """Report a sample once every queued test has finished.

    A sample with no tests, or with tests still queued or running,
    cannot be reported: the report is the lab's statement that the
    work is done. Failed and cancelled tests do not block.
    """
    sample = get_record(store, registry, "lab-sample", sample_id)
    require_date("reported_on", reported_on)
    if reported_on < str(sample["taken_on"]):
        raise ValidationError("reported_on is before taken_on")
    tests = sample_tests(store, registry, sample_id)
    if not tests:
        raise ConflictError(f"sample {sample['code']} has no lab tests to report")
    open_tests = [t for t in tests if t["status"] in ("queued", "running")]
    if open_tests:
        codes = ", ".join(str(t["code"]) for t in open_tests)
        raise ConflictError(f"sample {sample['code']} has unfinished tests: {codes}")
    with store.transaction():
        update_record(
            store, registry, "lab-sample", sample_id, {"reported_on": reported_on}, actor=actor
        )
        return transition_record(store, registry, "lab-sample", sample_id, "reported", actor=actor)
