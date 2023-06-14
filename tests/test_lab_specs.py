from collections.abc import Iterator
from contextlib import suppress
from pathlib import Path

import pytest

from sortmark.app import all_migrations, build_registry
from sortmark.domain_lab import LAB_SPECS, register_lab
from sortmark.errors import TransitionError, ValidationError
from sortmark.records import create_record, get_by_code, list_records
from sortmark.schema_lab import LAB_MIGRATIONS
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record, update_record


@pytest.fixture()
def registry() -> SpecRegistry:
    built = build_registry()
    with suppress(ValueError):  # already wired into build_registry
        register_lab(built)
    return built


@pytest.fixture()
def store(tmp_path: Path) -> Iterator[Store]:
    opened = Store(tmp_path / "plant.db")
    opened.migrate(all_migrations() + LAB_MIGRATIONS)
    yield opened
    opened.close()


def seed_base(store: Store, registry: SpecRegistry) -> dict[str, int]:
    """Facility, material, buyer, shipment and bale for lab tests."""
    facility = create_record(
        store,
        registry,
        "facility",
        {"code": "MRF1", "name": "North Plant", "city": "Leeds"},
    )
    material = create_record(
        store,
        registry,
        "material",
        {"code": "PET", "name": "PET bottles", "category": "plastic"},
    )
    buyer = create_record(
        store,
        registry,
        "party",
        {"code": "BUYER1", "name": "Repro Ltd", "kind": "buyer"},
    )
    shipment = create_record(
        store,
        registry,
        "shipment",
        {
            "code": "SHIP1",
            "facility_id": int(str(facility["id"])),
            "party_id": int(str(buyer["id"])),
            "material_id": int(str(material["id"])),
            "bale_count": 2,
            "total_kg": 24000,
            "price_cents_per_tonne": 13200,
        },
    )
    bale = create_record(
        store,
        registry,
        "bale",
        {
            "code": "BALE1",
            "facility_id": int(str(facility["id"])),
            "material_id": int(str(material["id"])),
            "weight_kg": 12000,
            "produced_on": "2026-12-20",
        },
    )
    return {
        "facility_id": int(str(facility["id"])),
        "material_id": int(str(material["id"])),
        "buyer_id": int(str(buyer["id"])),
        "shipment_id": int(str(shipment["id"])),
        "bale_id": int(str(bale["id"])),
    }


def test_migration_versions_are_27_28_29(store: Store) -> None:
    assert [version for version, _ in LAB_MIGRATIONS] == [27, 28, 29]
    assert store.migrate(LAB_MIGRATIONS) == []
    tables = store.table_names()
    for table in (
        "spec_limits",
        "lab_samples",
        "lab_tests",
        "test_results",
        "quality_certificates",
        "calibration_checks",
        "buyer_claims",
        "claim_evidence",
    ):
        assert table in tables
    assert store.integrity_check() == "ok"
    assert store.foreign_key_violations() == []


def test_register_lab_adds_eight_entities(registry: SpecRegistry) -> None:
    names = registry.names()
    for name in (
        "spec-limit",
        "lab-sample",
        "lab-test",
        "test-result",
        "quality-certificate",
        "calibration-check",
        "buyer-claim",
        "claim-evidence",
    ):
        assert name in names
    assert [spec.name for spec in LAB_SPECS] == [
        "spec-limit",
        "lab-sample",
        "lab-test",
        "test-result",
        "quality-certificate",
        "calibration-check",
        "buyer-claim",
        "claim-evidence",
    ]
    with pytest.raises(ValueError):
        register_lab(registry)


def seed_limit(
    store: Store, registry: SpecRegistry, ids: dict[str, int], *, activate: bool = True
) -> dict[str, object]:
    limit = create_record(
        store,
        registry,
        "spec-limit",
        {
            "code": "LIM1",
            "material_id": ids["material_id"],
            "party_id": ids["buyer_id"],
            "parameter": "contamination",
            "unit": "bp",
            "direction": "max",
            "limit_value": 200,
            "tolerance_value": 50,
            "effective_from": "2026-12-01",
        },
    )
    if activate:
        limit = transition_record(store, registry, "spec-limit", int(str(limit["id"])), "active")
    return limit


def seed_sample(store: Store, registry: SpecRegistry, ids: dict[str, int]) -> dict[str, object]:
    return create_record(
        store,
        registry,
        "lab-sample",
        {
            "code": "SMP1",
            "facility_id": ids["facility_id"],
            "material_id": ids["material_id"],
            "shipment_id": ids["shipment_id"],
            "bale_id": ids["bale_id"],
            "sample_kind": "composite",
            "taken_on": "2026-12-21",
            "taken_by": "lab tech",
            "weight_grams": 2500,
        },
    )


def test_spec_limit_defaults_lifecycle_and_bad_values(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    limit = seed_limit(store, registry, ids, activate=False)
    assert limit["status"] == "draft"
    assert limit["unit"] == "bp"
    assert limit["direction"] == "max"
    lid = int(str(limit["id"]))
    assert get_by_code(store, registry, "spec-limit", "lim1")["id"] == lid
    assert transition_record(store, registry, "spec-limit", lid, "active")["status"] == "active"
    with pytest.raises(TransitionError):
        transition_record(store, registry, "spec-limit", lid, "draft")
    with pytest.raises(TransitionError):
        update_record(store, registry, "spec-limit", lid, {"status": "expired"})
    assert transition_record(store, registry, "spec-limit", lid, "superseded")["status"] == (
        "superseded"
    )
    with pytest.raises(ValidationError):
        create_record(
            store,
            registry,
            "spec-limit",
            {
                "code": "LIM2",
                "material_id": ids["material_id"],
                "parameter": "smell",
                "effective_from": "2026-12-01",
            },
        )
    with pytest.raises(ValidationError):
        create_record(
            store,
            registry,
            "spec-limit",
            {
                "code": "LIM3",
                "material_id": 9999,
                "parameter": "ash",
                "effective_from": "2026-12-01",
            },
        )


def test_lab_sample_custody_lifecycle(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    sample = seed_sample(store, registry, ids)
    assert sample["status"] == "collected"
    assert sample["seal_ref"] == ""
    sid = int(str(sample["id"]))
    with pytest.raises(TransitionError):
        transition_record(store, registry, "lab-sample", sid, "received")
    for target in ("sealed", "in_transit", "received", "in_analysis", "reported", "retained"):
        moved = transition_record(store, registry, "lab-sample", sid, target)
        assert moved["status"] == target
    assert transition_record(store, registry, "lab-sample", sid, "disposed")["status"] == (
        "disposed"
    )
    assert len(list_records(store, registry, "lab-sample")) == 1
    with pytest.raises(ValidationError):
        create_record(
            store,
            registry,
            "lab-sample",
            {
                "code": "SMP2",
                "facility_id": ids["facility_id"],
                "material_id": ids["material_id"],
                "sample_kind": "bucket",
                "taken_on": "2026-12-21",
                "taken_by": "lab tech",
            },
        )


def test_lab_test_and_result_specs(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    limit = seed_limit(store, registry, ids)
    sample = seed_sample(store, registry, ids)
    test = create_record(
        store,
        registry,
        "lab-test",
        {
            "code": "TST1",
            "sample_id": int(str(sample["id"])),
            "spec_limit_id": int(str(limit["id"])),
            "parameter": "contamination",
            "method": "visual_sort",
        },
    )
    assert test["status"] == "queued"
    tid = int(str(test["id"]))
    assert transition_record(store, registry, "lab-test", tid, "running")["status"] == "running"
    result = create_record(
        store,
        registry,
        "test-result",
        {
            "code": "RES1",
            "test_id": tid,
            "sample_id": int(str(sample["id"])),
            "parameter": "contamination",
            "measured_value": 180,
            "limit_value": 200,
            "deviation_value": -20,
            "deviation_bp": -1000,
            "verdict": "pass",
            "recorded_on": "2026-12-23",
        },
    )
    assert result["status"] == "recorded"
    rid = int(str(result["id"]))
    assert transition_record(store, registry, "test-result", rid, "verified")["status"] == (
        "verified"
    )
    assert transition_record(store, registry, "test-result", rid, "void")["status"] == "void"
    with pytest.raises(ValidationError):
        create_record(
            store,
            registry,
            "test-result",
            {
                "code": "RES2",
                "test_id": tid,
                "sample_id": int(str(sample["id"])),
                "parameter": "contamination",
                "verdict": "maybe",
                "recorded_on": "2026-12-23",
            },
        )


def test_certificate_and_calibration_specs(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    certificate = create_record(
        store,
        registry,
        "quality-certificate",
        {
            "code": "CERT1",
            "shipment_id": ids["shipment_id"],
            "facility_id": ids["facility_id"],
            "material_id": ids["material_id"],
            "party_id": ids["buyer_id"],
            "result_count": 3,
            "pass_count": 2,
            "marginal_count": 1,
        },
    )
    assert certificate["status"] == "draft"
    assert certificate["fail_count"] == 0
    cid = int(str(certificate["id"]))
    assert transition_record(store, registry, "quality-certificate", cid, "issued")["status"] == (
        "issued"
    )
    assert transition_record(store, registry, "quality-certificate", cid, "expired")["status"] == (
        "expired"
    )
    check = create_record(
        store,
        registry,
        "calibration-check",
        {
            "code": "CAL1",
            "facility_id": ids["facility_id"],
            "instrument_name": "NIR-1",
            "parameter": "moisture",
            "reference_value": 1000,
            "measured_value": 1010,
            "deviation_value": 10,
            "tolerance_value": 25,
            "checked_on": "2026-12-22",
            "next_due_on": "2027-01-22",
        },
    )
    assert check["status"] == "recorded"
    assert check["verdict"] == "pass"
    kid = int(str(check["id"]))
    assert transition_record(store, registry, "calibration-check", kid, "verified")["status"] == (
        "verified"
    )


def test_buyer_claim_and_evidence_specs(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    claim = create_record(
        store,
        registry,
        "buyer-claim",
        {
            "code": "CLM1",
            "shipment_id": ids["shipment_id"],
            "party_id": ids["buyer_id"],
            "material_id": ids["material_id"],
            "claim_kind": "contamination",
            "claimed_on": "2027-01-05",
            "claimed_kg": 24000,
            "price_cents_per_tonne": 13200,
            "excess_bp": 200,
            "deduction_bp": 1500,
            "claimed_cents": 316800,
            "assessed_cents": 269280,
        },
    )
    assert claim["status"] == "open"
    assert claim["approved_cents"] == 0
    cid = int(str(claim["id"]))
    with pytest.raises(TransitionError):
        transition_record(store, registry, "buyer-claim", cid, "settled")
    for target in ("under_review", "evidence_requested", "under_review", "accepted", "settled"):
        moved = transition_record(store, registry, "buyer-claim", cid, target)
        assert moved["status"] == target
    evidence = create_record(
        store,
        registry,
        "claim-evidence",
        {
            "code": "EVD1",
            "claim_id": cid,
            "evidence_kind": "lab_report",
            "reference": "LAB-2027-001",
        },
    )
    assert evidence["status"] == "pending"
    eid = int(str(evidence["id"]))
    assert transition_record(store, registry, "claim-evidence", eid, "received")["status"] == (
        "received"
    )
    assert transition_record(store, registry, "claim-evidence", eid, "verified")["status"] == (
        "verified"
    )
    with pytest.raises(ValidationError):
        create_record(
            store,
            registry,
            "buyer-claim",
            {
                "code": "CLM2",
                "shipment_id": ids["shipment_id"],
                "party_id": ids["buyer_id"],
                "material_id": ids["material_id"],
                "claim_kind": "rudeness",
                "claimed_on": "2027-01-06",
            },
        )
    with pytest.raises(ValidationError):
        create_record(
            store,
            registry,
            "claim-evidence",
            {"code": "EVD2", "claim_id": 9999, "reference": "X"},
        )
