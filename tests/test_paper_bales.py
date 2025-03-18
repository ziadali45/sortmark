"""Paper bale receiving and moisture test operations."""

from typing import cast

import pytest

from paper_seed import seed_base
from sortmark.errors import ConflictError
from sortmark.paper_ops import receive_paper_bale
from sortmark.records import create_record, list_records, row_int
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
        moisture_bp=1000,
        prohibitives_bp=50,
        outthrow_bp=100,
    )
    bale = cast(dict[str, object], result["bale"])
    assert result["verdict"] == "accepted"
    assert result["grade_band"] == "standard"
    assert result["purchase_cents"] == 240000
    assert bale["status"] == "accepted"
    assert bale["net_g"] == 20000000
    assert bale["dry_g"] == 18000000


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
