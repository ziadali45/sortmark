"""Paper bale receiving and moisture test operations."""

from typing import cast

import pytest

from paper_seed import seed_bale, seed_base
from sortmark.errors import ConflictError, ValidationError
from sortmark.paper_ops import receive_paper_bale, record_moisture_test
from sortmark.records import create_record, get_record, list_records, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record


def test_receive_bale_accepts_and_prices_dry_corrected(
    store: Store, registry: SpecRegistry
) -> None:
    facility_id, grade_id = seed_base(store, registry)
    result = receive_paper_bale(
        store,
        registry,
        code="BALE-1",
        facility_id=facility_id,
        grade_id=grade_id,
        supplier="City Collections",
        received_on="2026-02-01",
        gross_g=20500000,
        tare_g=500000,
        moisture_bp=900,
        prohibitives_bp=50,
        outthrow_bp=100,
    )
    bale = cast(dict[str, object], result["bale"])
    assert result["verdict"] == "accepted"
    assert result["grade_band"] == "standard"
    assert result["purchase_cents"] == 242667
    assert bale["status"] == "accepted"
    assert bale["net_g"] == 20000000
    assert bale["dry_g"] == 18200000


def test_receive_wet_bale_rejected_but_recorded(store: Store, registry: SpecRegistry) -> None:
    facility_id, grade_id = seed_base(store, registry)
    result = receive_paper_bale(
        store,
        registry,
        code="BALE-WET",
        facility_id=facility_id,
        grade_id=grade_id,
        supplier="City Collections",
        received_on="2026-02-01",
        gross_g=20000000,
        moisture_bp=1500,
    )
    bale = cast(dict[str, object], result["bale"])
    assert result["verdict"] == "rejected"
    assert bale["status"] == "rejected"
    assert bale["dry_g"] == 17000000
    listed = list_records(store, registry, "paper-bale", filters={"status": "rejected"})
    assert [row["code"] for row in listed] == ["BALE-WET"]


def test_receive_marginal_bale_named_and_accepted(store: Store, registry: SpecRegistry) -> None:
    facility_id, grade_id = seed_base(store, registry)
    result = receive_paper_bale(
        store,
        registry,
        code="BALE-M",
        facility_id=facility_id,
        grade_id=grade_id,
        supplier="City Collections",
        received_on="2026-02-01",
        gross_g=20000000,
        moisture_bp=1100,
    )
    bale = cast(dict[str, object], result["bale"])
    assert result["verdict"] == "marginal"
    assert bale["status"] == "accepted"


def test_receive_refuses_paused_grade_and_wrong_facility(
    store: Store, registry: SpecRegistry
) -> None:
    facility_id, grade_id = seed_base(store, registry)
    other = create_record(
        store, registry, "facility", {"code": "MRF2", "name": "South Plant", "city": "Hull"}
    )
    with pytest.raises(ConflictError):
        receive_paper_bale(
            store,
            registry,
            code="BALE-X",
            facility_id=row_int(other, "id"),
            grade_id=grade_id,
            supplier="City Collections",
            received_on="2026-02-01",
            gross_g=20000000,
        )
    transition_record(store, registry, "paper-grade", grade_id, "paused")
    with pytest.raises(ConflictError):
        receive_paper_bale(
            store,
            registry,
            code="BALE-Y",
            facility_id=facility_id,
            grade_id=grade_id,
            supplier="City Collections",
            received_on="2026-02-01",
            gross_g=20000000,
        )
    assert list_records(store, registry, "paper-bale") == []


def test_moisture_test_restates_bale_and_rejects_wet(store: Store, registry: SpecRegistry) -> None:
    facility_id, grade_id = seed_base(store, registry)
    bale = seed_bale(store, registry, facility_id, grade_id)
    result = record_moisture_test(
        store,
        registry,
        code="MT-1",
        facility_id=facility_id,
        tested_on="2026-02-02",
        tester="amy",
        sample_wet_g=1000,
        sample_dry_g=850,
        bale_id=row_int(bale, "id"),
    )
    assert result["moisture_bp"] == 1500
    assert result["bale_status"] == "rejected"
    updated = get_record(store, registry, "paper-bale", row_int(bale, "id"))
    assert updated["status"] == "rejected"
    assert updated["moisture_bp"] == 1500
    assert updated["dry_g"] == 17000000


def test_moisture_test_within_limit_keeps_bale(store: Store, registry: SpecRegistry) -> None:
    facility_id, grade_id = seed_base(store, registry)
    bale = seed_bale(store, registry, facility_id, grade_id)
    result = record_moisture_test(
        store,
        registry,
        code="MT-1",
        facility_id=facility_id,
        tested_on="2026-02-02",
        tester="amy",
        sample_wet_g=1000,
        sample_dry_g=910,
        bale_id=row_int(bale, "id"),
    )
    assert result["moisture_bp"] == 900
    assert result["bale_status"] == "accepted"
    updated = get_record(store, registry, "paper-bale", row_int(bale, "id"))
    assert updated["dry_g"] == 18200000


def test_moisture_test_needs_a_subject_and_rolls_back(store: Store, registry: SpecRegistry) -> None:
    facility_id, grade_id = seed_base(store, registry)
    bale = seed_bale(store, registry, facility_id, grade_id)
    with pytest.raises(ValidationError):
        record_moisture_test(
            store,
            registry,
            code="MT-X",
            facility_id=facility_id,
            tested_on="2026-02-02",
            tester="amy",
            sample_wet_g=1000,
            sample_dry_g=900,
        )
    other = create_record(
        store, registry, "facility", {"code": "MRF2", "name": "South Plant", "city": "Hull"}
    )
    with pytest.raises(ConflictError):
        record_moisture_test(
            store,
            registry,
            code="MT-Y",
            facility_id=row_int(other, "id"),
            tested_on="2026-02-02",
            tester="amy",
            sample_wet_g=1000,
            sample_dry_g=900,
            bale_id=row_int(bale, "id"),
        )
    assert list_records(store, registry, "moisture-test") == []
    unchanged = get_record(store, registry, "paper-bale", row_int(bale, "id"))
    assert unchanged["moisture_bp"] == 1000
    assert unchanged["status"] == "accepted"
