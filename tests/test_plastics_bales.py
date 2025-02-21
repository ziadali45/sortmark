"""Plastics bale operations: receipt, sampling, washing, voiding."""

import pytest

from plastics_seed import seed_bale, seed_facility, seed_resin
from sortmark.errors import ConflictError
from sortmark.plastics import receive_plastic_bale, record_contamination_sample
from sortmark.records import list_records
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record


def test_receive_bale_grades_and_snapshots_price(store: Store, registry: SpecRegistry) -> None:
    facility_id = seed_facility(store, registry)
    resin_id = seed_resin(store, registry)
    result = receive_plastic_bale(
        store,
        registry,
        code="BALE1",
        facility_id=facility_id,
        resin_id=resin_id,
        received_on="2026-03-02",
        gross_kg=1000,
        contamination_bp=800,
    )
    assert result["bale_grade"] == "standard"
    assert result["net_kg"] == 920
    assert result["contamination_kg"] == 80
    assert result["price_cents_per_kg"] == 35
    assert result["effective_price_cents_per_kg"] == 32
    assert result["total_cents"] == 28980
    assert result["rejected"] is False
    bale = result["bale"]
    assert isinstance(bale, dict)
    assert bale["status"] == "graded"


def test_receive_bale_past_limit_is_recorded_then_rejected(
    store: Store, registry: SpecRegistry
) -> None:
    facility_id = seed_facility(store, registry)
    resin_id = seed_resin(store, registry)
    result = receive_plastic_bale(
        store,
        registry,
        code="BALE9",
        facility_id=facility_id,
        resin_id=resin_id,
        received_on="2026-03-02",
        gross_kg=1000,
        contamination_bp=1600,
    )
    assert result["bale_grade"] == "reject"
    assert result["net_kg"] == 840
    assert result["total_cents"] == 0
    assert result["rejected"] is True
    bale = result["bale"]
    assert isinstance(bale, dict)
    assert bale["status"] == "rejected"


def test_receive_bale_refuses_inactive_resin_and_rolls_back(
    store: Store, registry: SpecRegistry
) -> None:
    facility_id = seed_facility(store, registry)
    resin_id = seed_resin(store, registry, activate=False)
    with pytest.raises(ConflictError):
        receive_plastic_bale(
            store,
            registry,
            code="BALE1",
            facility_id=facility_id,
            resin_id=resin_id,
            received_on="2026-03-02",
            gross_kg=1000,
            contamination_bp=800,
        )
    assert list_records(store, registry, "plastic-bale") == []


def test_sample_verdicts_against_resin_limit(store: Store, registry: SpecRegistry) -> None:
    facility_id = seed_facility(store, registry)
    resin_id = seed_resin(store, registry)
    bale_id = seed_bale(store, registry, facility_id, resin_id)
    passed = record_contamination_sample(
        store,
        registry,
        code="SMP1",
        facility_id=facility_id,
        bale_id=bale_id,
        sampled_on="2026-03-03",
        sample_grams=1000,
        contaminant_grams=80,
    )
    assert passed["contamination_bp"] == 800
    assert passed["limit_bp"] == 800
    assert passed["verdict"] == "pass"
    marginal = record_contamination_sample(
        store,
        registry,
        code="SMP2",
        facility_id=facility_id,
        bale_id=bale_id,
        sampled_on="2026-03-03",
        sample_grams=1000,
        contaminant_grams=120,
    )
    assert marginal["contamination_bp"] == 1200
    assert marginal["verdict"] == "marginal"


def test_sample_refuses_other_facility_and_rejected_bale(
    store: Store, registry: SpecRegistry
) -> None:
    facility_id = seed_facility(store, registry)
    other_id = seed_facility(store, registry, code="MRF2")
    resin_id = seed_resin(store, registry)
    bale_id = seed_bale(store, registry, facility_id, resin_id)
    with pytest.raises(ConflictError):
        record_contamination_sample(
            store,
            registry,
            code="SMP1",
            facility_id=other_id,
            bale_id=bale_id,
            sampled_on="2026-03-03",
            sample_grams=1000,
            contaminant_grams=80,
        )
    transition_record(store, registry, "plastic-bale", bale_id, "rejected")
    with pytest.raises(ConflictError):
        record_contamination_sample(
            store,
            registry,
            code="SMP2",
            facility_id=facility_id,
            bale_id=bale_id,
            sampled_on="2026-03-03",
            sample_grams=1000,
            contaminant_grams=80,
        )
    assert list_records(store, registry, "contamination-sample") == []
