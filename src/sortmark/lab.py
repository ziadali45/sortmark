"""Output quality lab: custody, verdicts, certificates, claims.

Measured values are integers in basis points or parts per million
(1 bp = 100 ppm exactly); conversion rounds half-up once through
:mod:`sortmark.money`, the one rounding rule for the codebase. A
result is judged against the spec limit snapshotted onto it: inside
the limit it passes, inside the tolerance band beyond the limit it
is marginal, beyond the band it fails. Deviation is signed in the
measured unit (positive means over a maximum limit or under a
minimum limit, i.e. worse than contract) and also expressed in
basis points of the limit so parameters compare on one scale.

Buyer claims price the shortfall with a marginal deduction
schedule: the first 50 bp of excess is grace, then each further
basis point of excess deducts a rising share of the load value,
capped at the whole value. Every multi-step operation (custody
moves with dates, recording a result, issuing a certificate,
deciding a claim) runs in one transaction and moves status only
through the spec transitions.
"""

from __future__ import annotations

from dataclasses import dataclass

from sortmark.errors import ConflictError, ValidationError
from sortmark.money import bp_share_cents, div_half_up, kg_value_cents
from sortmark.money import require_non_negative as _require_non_negative
from sortmark.records import create_record, get_record, list_records, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record, update_record
from sortmark.validation import days_between, require_date

PPM_PER_BP = 100
BP_WHOLE = 10_000


def bp_to_ppm(value_bp: int) -> int:
    """Basis points to parts per million, exact (x100)."""
    _require_non_negative("value_bp", value_bp)
    return value_bp * PPM_PER_BP


def ppm_to_bp(value_ppm: int) -> int:
    """Parts per million to basis points, half-up (250 ppm = 3 bp)."""
    _require_non_negative("value_ppm", value_ppm)
    return div_half_up(value_ppm, PPM_PER_BP)


def convert_value(value: int, *, from_unit: str, to_unit: str) -> int:
    """Convert a measured value between ``bp`` and ``ppm``."""
    _require_non_negative("value", value)
    if from_unit not in ("bp", "ppm") or to_unit not in ("bp", "ppm"):
        raise ValidationError("unit must be bp or ppm")
    if from_unit == to_unit:
        return value
    if from_unit == "bp":
        return bp_to_ppm(value)
    return ppm_to_bp(value)


def deviation_value(measured: int, limit: int, *, direction: str = "max") -> int:
    """Signed excess over contract, in the measured unit.

    Positive is worse than the limit (over a maximum, under a
    minimum); negative is headroom inside the limit.
    """
    _require_non_negative("measured", measured)
    _require_non_negative("limit", limit)
    if direction == "max":
        return measured - limit
    if direction == "min":
        return limit - measured
    raise ValidationError("direction must be max or min")


def deviation_bp(deviation: int, limit: int) -> int:
    """Deviation as basis points of the limit, half-up, signed.

    A zero limit has no scale: any positive deviation reports the
    whole 10000 bp, headroom or exact compliance reports zero.
    """
    if isinstance(deviation, bool) or not isinstance(deviation, int):
        raise ValidationError("deviation must be an integer")
    _require_non_negative("limit", limit)
    if limit == 0:
        return BP_WHOLE if deviation > 0 else 0
    return div_half_up(deviation * BP_WHOLE, limit)


@dataclass(frozen=True)
class Verdict:
    """One measured value judged against one limit."""

    verdict: str
    deviation_value: int
    deviation_bp: int


def judge_result(
    measured: int,
    limit: int,
    *,
    direction: str = "max",
    tolerance: int = 0,
) -> Verdict:
    """Pass inside the limit, marginal inside tolerance, else fail."""
    _require_non_negative("tolerance", tolerance)
    deviation = deviation_value(measured, limit, direction=direction)
    if deviation <= 0:
        verdict = "pass"
    elif deviation <= tolerance:
        verdict = "marginal"
    else:
        verdict = "fail"
    return Verdict(
        verdict=verdict,
        deviation_value=deviation,
        deviation_bp=deviation_bp(deviation, limit),
    )


# Marginal deduction schedule: (band width in excess bp, deduction
# bp charged per excess bp inside the band). The final band is open.
DEDUCTION_BANDS: tuple[tuple[int | None, int], ...] = (
    (50, 0),
    (150, 10),
    (300, 20),
    (None, 40),
)


def deduction_bp_for_excess(excess_bp: int) -> int:
    """Deduction share for an excess, by the marginal schedule.

    50 bp of excess deducts nothing, 200 bp deducts 1500 bp of the
    load value, 500 bp deducts 7500 bp, and the share is capped at
    the whole 10000 bp however large the excess.
    """
    _require_non_negative("excess_bp", excess_bp)
    remaining = excess_bp
    deduction = 0
    for width, rate in DEDUCTION_BANDS:
        if remaining <= 0:
            break
        in_band = remaining if width is None else min(remaining, width)
        deduction += in_band * rate
        remaining -= in_band
    return min(deduction, BP_WHOLE)


@dataclass(frozen=True)
class ClaimValuation:
    """Itemised buyer-claim value in integer cents."""

    gross_cents: int
    deduction_bp: int
    deduction_cents: int
    net_cents: int


def claim_valuation(claimed_kg: int, price_cents_per_tonne: int, excess_bp: int) -> ClaimValuation:
    """Value a claimed shortfall: gross, scheduled deduction, net.

    The gross is the claimed weight at the contract price; the
    deduction is the schedule share of that gross, half-up once.
    """
    gross = kg_value_cents(claimed_kg, price_cents_per_tonne)
    deduction_bp = deduction_bp_for_excess(excess_bp)
    deduction = bp_share_cents(gross, deduction_bp)
    return ClaimValuation(
        gross_cents=gross,
        deduction_bp=deduction_bp,
        deduction_cents=deduction,
        net_cents=gross - deduction,
    )


def _optional_id(values: dict[str, object], field: str) -> int | None:
    value = values.get(field)
    return None if value is None else int(str(value))


def register_sample(
    store: Store,
    registry: SpecRegistry,
    values: dict[str, object],
    *,
    actor: str = "cli",
) -> dict[str, object]:
    """Register a sample cut from a bale or a shipment.

    At least one source is required, and the sample's material and
    facility must agree with that source, so a result can never be
    attached to a bale of another material or plant. A rejected
    bale cannot be sampled for certification.
    """
    bale_id = _optional_id(values, "bale_id")
    shipment_id = _optional_id(values, "shipment_id")
    if bale_id is None and shipment_id is None:
        raise ValidationError("a lab sample needs a bale_id or a shipment_id")
    material_id = int(str(values["material_id"]))
    facility_id = int(str(values["facility_id"]))
    if bale_id is not None:
        bale = get_record(store, registry, "bale", bale_id)
        if bale["status"] == "rejected":
            raise ConflictError(f"bale {bale['code']} is rejected and cannot be sampled")
        if row_int(bale, "material_id") != material_id:
            raise ConflictError(f"bale {bale['code']} is not the sampled material")
        if row_int(bale, "facility_id") != facility_id:
            raise ConflictError(f"bale {bale['code']} is not at the sampling facility")
    if shipment_id is not None:
        shipment = get_record(store, registry, "shipment", shipment_id)
        if shipment["status"] == "cancelled":
            raise ConflictError(f"shipment {shipment['code']} is cancelled")
        if row_int(shipment, "material_id") != material_id:
            raise ConflictError(f"shipment {shipment['code']} is not the sampled material")
        if row_int(shipment, "facility_id") != facility_id:
            raise ConflictError(f"shipment {shipment['code']} is not at the sampling facility")
    prepared = {key: value for key, value in values.items() if value is not None}
    return create_record(store, registry, "lab-sample", prepared, actor=actor)


def seal_sample(
    store: Store,
    registry: SpecRegistry,
    sample_id: int,
    *,
    seal_ref: str,
    actor: str = "cli",
) -> dict[str, object]:
    """Seal a collected sample under a tamper seal reference."""
    if not seal_ref.strip():
        raise ValidationError("seal_ref must be a non-empty string")
    with store.transaction():
        update_record(store, registry, "lab-sample", sample_id, {"seal_ref": seal_ref}, actor=actor)
        return transition_record(store, registry, "lab-sample", sample_id, "sealed", actor=actor)


def dispatch_sample(
    store: Store, registry: SpecRegistry, sample_id: int, *, actor: str = "cli"
) -> dict[str, object]:
    """Send a sealed sample to the lab."""
    return transition_record(store, registry, "lab-sample", sample_id, "in_transit", actor=actor)


def receive_sample(
    store: Store,
    registry: SpecRegistry,
    sample_id: int,
    *,
    received_on: str,
    actor: str = "cli",
) -> dict[str, object]:
    """Receive a sealed or in-transit sample into the lab.

    Receipt cannot predate collection; the received date starts
    the turnaround clock the reports measure.
    """
    sample = get_record(store, registry, "lab-sample", sample_id)
    require_date("received_on", received_on)
    if received_on < str(sample["taken_on"]):
        raise ValidationError("received_on is before taken_on")
    with store.transaction():
        update_record(
            store, registry, "lab-sample", sample_id, {"received_on": received_on}, actor=actor
        )
        return transition_record(store, registry, "lab-sample", sample_id, "received", actor=actor)


def turnaround_days(sample: dict[str, object]) -> int | None:
    """Whole days from collection to report, or None if unreported."""
    reported_on = str(sample["reported_on"])
    if not reported_on:
        return None
    return days_between("taken_on", sample["taken_on"], "reported_on", reported_on)


def sample_tests(store: Store, registry: SpecRegistry, sample_id: int) -> list[dict[str, object]]:
    """Every lab test queued against one sample, in id order."""
    get_record(store, registry, "lab-sample", sample_id)
    return list_records(store, registry, "lab-test", filters={"sample_id": sample_id}, limit=1000)


def schedule_test(
    store: Store,
    registry: SpecRegistry,
    values: dict[str, object],
    *,
    actor: str = "cli",
) -> dict[str, object]:
    """Queue a test against a received sample.

    The sample must be in the lab (received or already in
    analysis). A named spec limit must be active, judge the same
    parameter, and belong to the sample's material, so a result is
    never compared with another material's contract.
    """
    sample = get_record(store, registry, "lab-sample", int(str(values["sample_id"])))
    if sample["status"] not in ("received", "in_analysis"):
        raise ConflictError(f"sample {sample['code']} is {sample['status']}, not in the lab")
    limit_id = _optional_id(values, "spec_limit_id")
    if limit_id is not None:
        limit = get_record(store, registry, "spec-limit", limit_id)
        if limit["status"] != "active":
            raise ConflictError(f"spec limit {limit['code']} is {limit['status']}, not active")
        if limit["parameter"] != values["parameter"]:
            raise ConflictError(
                f"spec limit {limit['code']} judges {limit['parameter']}, not {values['parameter']}"
            )
        if row_int(limit, "material_id") != row_int(sample, "material_id"):
            raise ConflictError(f"spec limit {limit['code']} is for another material")
    prepared = {key: value for key, value in values.items() if value is not None}
    return create_record(store, registry, "lab-test", prepared, actor=actor)


def start_test(
    store: Store,
    registry: SpecRegistry,
    test_id: int,
    *,
    analyst: str,
    started_on: str,
    actor: str = "cli",
) -> dict[str, object]:
    """Start a queued test and move its sample into analysis."""
    test = get_record(store, registry, "lab-test", test_id)
    require_date("started_on", started_on)
    sample = get_record(store, registry, "lab-sample", row_int(test, "sample_id"))
    if started_on < str(sample["received_on"] or sample["taken_on"]):
        raise ValidationError("started_on is before the sample reached the lab")
    with store.transaction():
        update_record(
            store,
            registry,
            "lab-test",
            test_id,
            {"analyst": analyst, "started_on": started_on},
            actor=actor,
        )
        started = transition_record(store, registry, "lab-test", test_id, "running", actor=actor)
        if sample["status"] == "received":
            transition_record(
                store, registry, "lab-sample", row_int(sample, "id"), "in_analysis", actor=actor
            )
        return started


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


def shipment_results(
    store: Store, registry: SpecRegistry, shipment_id: int, *, verified_only: bool = True
) -> list[dict[str, object]]:
    """Results behind a shipment, through its samples, in id order."""
    get_record(store, registry, "shipment", shipment_id)
    status_clause = "AND r.status = 'verified'" if verified_only else "AND r.status != 'void'"
    return store.query(
        "SELECT r.* FROM test_results r "
        "JOIN lab_samples s ON s.id = r.sample_id "
        f"WHERE s.shipment_id = ? {status_clause} ORDER BY r.id",
        (shipment_id,),
    )


def certificate_blockers(results: list[dict[str, object]]) -> tuple[str, ...]:
    """Reasons verified results cannot support a certificate."""
    if not results:
        return ("no verified test results for this shipment",)
    blockers: list[str] = []
    for result in results:
        if result["verdict"] == "fail":
            blockers.append(
                f"result {result['code']} failed {result['parameter']} "
                f"by {result['deviation_value']} {result['unit']}"
            )
    return tuple(blockers)


def issue_certificate(
    store: Store,
    registry: SpecRegistry,
    *,
    code: str,
    shipment_id: int,
    issued_on: str,
    expires_on: str = "",
    actor: str = "cli",
) -> dict[str, object]:
    """Issue a quality certificate gated on passing verified results.

    At least one verified result must stand behind the shipment and
    none may have failed; marginal results are counted and shown,
    not hidden. Counts and the worst deviation are snapshotted,
    and creation plus the move to issued are one transaction.
    """
    shipment = get_record(store, registry, "shipment", shipment_id)
    if shipment["status"] == "cancelled":
        raise ConflictError(f"shipment {shipment['code']} is cancelled")
    require_date("issued_on", issued_on)
    if expires_on:
        require_date("expires_on", expires_on)
        if expires_on < issued_on:
            raise ValidationError("expires_on is before issued_on")
    results = shipment_results(store, registry, shipment_id)
    blockers = certificate_blockers(results)
    if blockers:
        raise ConflictError("; ".join(blockers))
    samples = list_records(
        store, registry, "lab-sample", filters={"shipment_id": shipment_id}, limit=1000
    )
    with store.transaction():
        certificate = create_record(
            store,
            registry,
            "quality-certificate",
            {
                "code": code,
                "shipment_id": shipment_id,
                "facility_id": row_int(shipment, "facility_id"),
                "material_id": row_int(shipment, "material_id"),
                "party_id": row_int(shipment, "party_id"),
                "sample_id": row_int(samples[0], "id") if samples else None,
                "issued_on": issued_on,
                "expires_on": expires_on,
                "result_count": len(results),
                "pass_count": sum(1 for r in results if r["verdict"] == "pass"),
                "marginal_count": sum(1 for r in results if r["verdict"] == "marginal"),
                "fail_count": 0,
                "worst_deviation_bp": max(row_int(r, "deviation_bp") for r in results),
            },
            actor=actor,
        )
        return transition_record(
            store,
            registry,
            "quality-certificate",
            row_int(certificate, "id"),
            "issued",
            actor=actor,
        )


def revoke_certificate(
    store: Store, registry: SpecRegistry, certificate_id: int, *, actor: str = "cli"
) -> dict[str, object]:
    """Revoke a draft or issued certificate."""
    return transition_record(
        store, registry, "quality-certificate", certificate_id, "revoked", actor=actor
    )


def open_claim(
    store: Store,
    registry: SpecRegistry,
    values: dict[str, object],
    *,
    actor: str = "cli",
) -> dict[str, object]:
    """Open a buyer claim priced by the deduction schedule.

    The claimant must be the shipment's buyer and the material the
    shipment's material. Claimed cents are the gross shortfall
    value; assessed cents are the gross less the scheduled
    deduction for the measured excess, both snapshotted at open.
    """
    shipment = get_record(store, registry, "shipment", int(str(values["shipment_id"])))
    if row_int(shipment, "party_id") != int(str(values["party_id"])):
        raise ConflictError(f"shipment {shipment['code']} was not sold to this buyer")
    if row_int(shipment, "material_id") != int(str(values["material_id"])):
        raise ConflictError(f"shipment {shipment['code']} is not the claimed material")
    certificate_id = _optional_id(values, "certificate_id")
    if certificate_id is not None:
        certificate = get_record(store, registry, "quality-certificate", certificate_id)
        if row_int(certificate, "shipment_id") != row_int(shipment, "id"):
            raise ConflictError(f"certificate {certificate['code']} covers another shipment")
    valuation = claim_valuation(
        int(str(values["claimed_kg"])),
        int(str(values["price_cents_per_tonne"])),
        int(str(values["excess_bp"])),
    )
    prepared = {key: value for key, value in values.items() if value is not None}
    prepared["deduction_bp"] = valuation.deduction_bp
    prepared["claimed_cents"] = valuation.gross_cents
    prepared["assessed_cents"] = valuation.net_cents
    return create_record(store, registry, "buyer-claim", prepared, actor=actor)


def add_claim_evidence(
    store: Store,
    registry: SpecRegistry,
    values: dict[str, object],
    *,
    actor: str = "cli",
) -> dict[str, object]:
    """Attach evidence to a claim that is still being decided."""
    claim = get_record(store, registry, "buyer-claim", int(str(values["claim_id"])))
    if claim["status"] not in ("open", "under_review", "evidence_requested"):
        raise ConflictError(f"claim {claim['code']} is {claim['status']}, evidence is closed")
    prepared = {key: value for key, value in values.items() if value is not None}
    with store.transaction():
        evidence = create_record(store, registry, "claim-evidence", prepared, actor=actor)
        if str(prepared.get("received_on") or ""):
            evidence = transition_record(
                store, registry, "claim-evidence", row_int(evidence, "id"), "received", actor=actor
            )
        return evidence


def verify_claim_evidence(
    store: Store, registry: SpecRegistry, evidence_id: int, *, actor: str = "cli"
) -> dict[str, object]:
    """Verify received claim evidence."""
    return transition_record(
        store, registry, "claim-evidence", evidence_id, "verified", actor=actor
    )


def claim_evidence_rows(
    store: Store, registry: SpecRegistry, claim_id: int
) -> list[dict[str, object]]:
    """Every evidence row on one claim, in id order."""
    get_record(store, registry, "buyer-claim", claim_id)
    return list_records(
        store, registry, "claim-evidence", filters={"claim_id": claim_id}, limit=1000
    )


def review_claim(
    store: Store, registry: SpecRegistry, claim_id: int, *, actor: str = "cli"
) -> dict[str, object]:
    """Move an open or evidence-awaiting claim under review."""
    return transition_record(store, registry, "buyer-claim", claim_id, "under_review", actor=actor)


def request_claim_evidence(
    store: Store, registry: SpecRegistry, claim_id: int, *, actor: str = "cli"
) -> dict[str, object]:
    """Ask the buyer for more evidence on a claim under review."""
    return transition_record(
        store, registry, "buyer-claim", claim_id, "evidence_requested", actor=actor
    )


DECISIONS = ("accepted", "partially_accepted", "rejected")


def decide_claim(
    store: Store,
    registry: SpecRegistry,
    claim_id: int,
    *,
    decision: str,
    decided_on: str,
    approved_cents: int | None = None,
    actor: str = "cli",
) -> dict[str, object]:
    """Decide a claim under review, in one transaction.

    Accepting in full approves the assessed cents; accepting in
    part approves a stated amount below the assessment; rejecting
    approves nothing. Any approval needs at least one verified
    evidence row, so money never moves on an unsupported claim.
    """
    claim = get_record(store, registry, "buyer-claim", claim_id)
    if decision not in DECISIONS:
        raise ValidationError(f"decision must be one of {', '.join(DECISIONS)}")
    require_date("decided_on", decided_on)
    if decided_on < str(claim["claimed_on"]):
        raise ValidationError("decided_on is before claimed_on")
    assessed = row_int(claim, "assessed_cents")
    if decision == "accepted":
        approved = assessed if approved_cents is None else approved_cents
        if approved != assessed:
            raise ValidationError("an accepted claim approves the assessed cents")
    elif decision == "partially_accepted":
        if approved_cents is None:
            raise ValidationError("a partial acceptance needs approved_cents")
        approved = approved_cents
        if not 0 < approved < assessed:
            raise ValidationError("approved_cents must be below the assessed cents")
    else:
        if approved_cents not in (None, 0):
            raise ValidationError("a rejected claim approves no cents")
        approved = 0
    if approved > 0:
        verified = [
            row
            for row in claim_evidence_rows(store, registry, claim_id)
            if row["status"] == "verified"
        ]
        if not verified:
            raise ConflictError(f"claim {claim['code']} has no verified evidence")
    with store.transaction():
        update_record(
            store,
            registry,
            "buyer-claim",
            claim_id,
            {"decision": decision, "decided_on": decided_on, "approved_cents": approved},
            actor=actor,
        )
        return transition_record(store, registry, "buyer-claim", claim_id, decision, actor=actor)


def settle_claim(
    store: Store, registry: SpecRegistry, claim_id: int, *, actor: str = "cli"
) -> dict[str, object]:
    """Settle an accepted or partially accepted claim."""
    return transition_record(store, registry, "buyer-claim", claim_id, "settled", actor=actor)


def activate_spec_limit(
    store: Store, registry: SpecRegistry, limit_id: int, *, actor: str = "cli"
) -> dict[str, object]:
    """Activate a draft spec limit whose window is coherent."""
    limit = get_record(store, registry, "spec-limit", limit_id)
    effective_to = str(limit["effective_to"])
    if effective_to and effective_to < str(limit["effective_from"]):
        raise ValidationError("effective_to is before effective_from")
    return transition_record(store, registry, "spec-limit", limit_id, "active", actor=actor)


def calibration_verdict(measured: int, reference: int, tolerance: int) -> tuple[str, int]:
    """Pass when the instrument reads within tolerance of reference.

    Returns the verdict and the signed deviation (measured minus
    reference) in the measured unit.
    """
    _require_non_negative("measured", measured)
    _require_non_negative("reference", reference)
    _require_non_negative("tolerance", tolerance)
    deviation = measured - reference
    return ("pass" if abs(deviation) <= tolerance else "fail", deviation)


def record_calibration(
    store: Store,
    registry: SpecRegistry,
    values: dict[str, object],
    *,
    actor: str = "cli",
) -> dict[str, object]:
    """Record an instrument calibration check with its verdict.

    The deviation and verdict are computed from the reference and
    measured values, never taken from the caller, and a next-due
    date before the check date is refused.
    """
    verdict, deviation = calibration_verdict(
        int(str(values["measured_value"])),
        int(str(values["reference_value"])),
        int(str(values.get("tolerance_value") or 0)),
    )
    checked_on = require_date("checked_on", values["checked_on"])
    next_due_on = str(values.get("next_due_on") or "")
    if next_due_on:
        require_date("next_due_on", next_due_on)
        if next_due_on < checked_on:
            raise ValidationError("next_due_on is before checked_on")
    prepared = {key: value for key, value in values.items() if value is not None}
    prepared["deviation_value"] = deviation
    prepared["verdict"] = verdict
    return create_record(store, registry, "calibration-check", prepared, actor=actor)


def verify_calibration(
    store: Store, registry: SpecRegistry, check_id: int, *, actor: str = "cli"
) -> dict[str, object]:
    """Verify a recorded calibration check."""
    return transition_record(
        store, registry, "calibration-check", check_id, "verified", actor=actor
    )
