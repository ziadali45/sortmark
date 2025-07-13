"""RDF operations: gate, shred, bales, lots, tests, targets."""

import pytest

from sortmark.errors import ConflictError, ValidationError
from sortmark.rdf_ops import (
    accept_rdf_feedstock,
    assess_rdf_target,
    book_aggregate_lot,
    book_rdf_bale,
    complete_rdf_batch,
    dispatch_rdf_shipment,
    issue_calorific_test,
    manifest_fines_lot,
)
from sortmark.records import create_record, get_record, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store


def seed_facility(store: Store, registry: SpecRegistry, code: str = "MRF1") -> int:
    facility = create_record(
        store, registry, "facility", {"code": code, "name": "North Plant", "city": "Leeds"}
    )
    return row_int(facility, "id")


def seed_feedstock(
    store: Store,
    registry: SpecRegistry,
    facility_id: int,
    *,
    code: str = "FS-1",
    chlorine_bp: int = 40,
    moisture_bp: int = 1000,
) -> dict[str, object]:
    return create_record(
        store,
        registry,
        "rdf-feedstock",
        {
            "code": code,
            "facility_id": facility_id,
            "label": "Plastic rejects",
            "category": "plastic_reject",
            "received_on": "2026-03-02",
            "gross_grams": 2_000_000,
            "moisture_bp": moisture_bp,
            "chlorine_bp": chlorine_bp,
            "inert_bp": 500,
        },
    )


def seed_batch(
    store: Store,
    registry: SpecRegistry,
    facility_id: int,
    feedstock_id: int | None,
    *,
    code: str = "RB-1",
    input_grams: int = 2_000_000,
) -> dict[str, object]:
    values: dict[str, object] = {
        "code": code,
        "facility_id": facility_id,
        "label": "March shred",
        "started_on": "2026-03-03",
        "operator": "Jo",
        "input_grams": input_grams,
    }
    if feedstock_id is not None:
        values["rdf_feedstock_id"] = feedstock_id
    return create_record(store, registry, "rdf-batch", values)


def test_accept_feedstock_values_and_gates(store: Store, registry: SpecRegistry) -> None:
    facility_id = seed_facility(store, registry)
    feedstock = seed_feedstock(store, registry, facility_id)
    result = accept_rdf_feedstock(store, registry, row_int(feedstock, "id"))
    assert result["verdict"] == "accept"
    assert result["expected_rdf_grams"] == 1_520_000
    assert result["total_cents"] == 72960
    assert result["dry_grams"] == 1_800_000
    stored = get_record(store, registry, "rdf-feedstock", row_int(feedstock, "id"))
    assert stored["status"] == "accepted"
    assert row_int(stored, "total_cents") == 72960
    with pytest.raises(ConflictError):
        accept_rdf_feedstock(store, registry, row_int(feedstock, "id"))


def test_accept_feedstock_quarantine_and_reject(store: Store, registry: SpecRegistry) -> None:
    facility_id = seed_facility(store, registry)
    salty = seed_feedstock(store, registry, facility_id, code="FS-2", chlorine_bp=150)
    result = accept_rdf_feedstock(store, registry, row_int(salty, "id"))
    assert result["verdict"] == "quarantine"
    stored = get_record(store, registry, "rdf-feedstock", row_int(salty, "id"))
    assert stored["status"] == "quarantined"
    again = accept_rdf_feedstock(store, registry, row_int(salty, "id"))
    assert again["verdict"] == "quarantine"
    toxic = seed_feedstock(store, registry, facility_id, code="FS-3", chlorine_bp=300)
    rejected = accept_rdf_feedstock(store, registry, row_int(toxic, "id"))
    assert rejected["verdict"] == "reject"
    assert get_record(store, registry, "rdf-feedstock", row_int(toxic, "id"))["status"] == (
        "rejected"
    )
    wet = seed_feedstock(store, registry, facility_id, code="FS-4", moisture_bp=5000)
    assert accept_rdf_feedstock(store, registry, row_int(wet, "id"))["verdict"] == "quarantine"


def test_complete_batch_yield_and_feedstock_transition(
    store: Store, registry: SpecRegistry
) -> None:
    facility_id = seed_facility(store, registry)
    feedstock = seed_feedstock(store, registry, facility_id)
    accept_rdf_feedstock(store, registry, row_int(feedstock, "id"))
    batch = seed_batch(store, registry, facility_id, row_int(feedstock, "id"))
    result = complete_rdf_batch(
        store,
        registry,
        row_int(batch, "id"),
        rdf_grams=1_520_000,
        aggregate_grams=200_000,
        fines_grams=150_000,
        reject_grams=100_000,
    )
    assert result["yield_bp"] == 7600
    assert result["yield_verdict"] == "on_target"
    assert result["category"] == "plastic_reject"
    assert result["loss_grams"] == 30_000
    assert get_record(store, registry, "rdf-batch", row_int(batch, "id"))["status"] == "completed"
    stored = get_record(store, registry, "rdf-feedstock", row_int(feedstock, "id"))
    assert stored["status"] == "processed"
    with pytest.raises(ConflictError):
        complete_rdf_batch(store, registry, row_int(batch, "id"), rdf_grams=1)


def test_complete_batch_refusals_roll_back(store: Store, registry: SpecRegistry) -> None:
    facility_id = seed_facility(store, registry)
    other_id = seed_facility(store, registry, code="MRF2")
    feedstock = seed_feedstock(store, registry, facility_id)
    unaccepted = seed_batch(store, registry, facility_id, row_int(feedstock, "id"), code="RB-2")
    with pytest.raises(ConflictError):
        complete_rdf_batch(store, registry, row_int(unaccepted, "id"), rdf_grams=1000)
    assert get_record(store, registry, "rdf-batch", row_int(unaccepted, "id"))["status"] == (
        "planned"
    )
    accept_rdf_feedstock(store, registry, row_int(feedstock, "id"))
    foreign = seed_batch(store, registry, other_id, row_int(feedstock, "id"), code="RB-3")
    with pytest.raises(ConflictError):
        complete_rdf_batch(store, registry, row_int(foreign, "id"), rdf_grams=1000)
    oversized = seed_batch(
        store, registry, facility_id, row_int(feedstock, "id"), code="RB-4", input_grams=3_000_000
    )
    with pytest.raises(ValidationError):
        complete_rdf_batch(store, registry, row_int(oversized, "id"), rdf_grams=1000)
    batch = seed_batch(store, registry, facility_id, row_int(feedstock, "id"), code="RB-5")
    with pytest.raises(ValidationError):
        complete_rdf_batch(store, registry, row_int(batch, "id"), rdf_grams=2_000_001)
    assert row_int(get_record(store, registry, "rdf-batch", row_int(batch, "id")), "rdf_grams") == 0


def test_book_bale_and_aggregate(store: Store, registry: SpecRegistry) -> None:
    facility_id = seed_facility(store, registry)
    other_id = seed_facility(store, registry, code="MRF2")
    batch = seed_batch(store, registry, facility_id, None)
    result = book_rdf_bale(
        store,
        registry,
        code="BALE-1",
        facility_id=facility_id,
        label="Kiln bale",
        grade="standard",
        grams=1_000_000,
        volume_litres=1800,
        calorific_kj_per_kg=19000,
        moisture_bp=1000,
        chlorine_bp=40,
        rdf_batch_id=row_int(batch, "id"),
    )
    assert result["price_cents_per_kg"] == 38
    assert result["total_cents"] == 46740
    assert result["calorific_band"] == "premium"
    assert result["density_kg_per_m3"] == 556
    assert result["factor_bp"] == 12300
    with pytest.raises(ConflictError):
        book_rdf_bale(
            store,
            registry,
            code="BALE-2",
            facility_id=other_id,
            label="Foreign",
            grade="standard",
            grams=1000,
            rdf_batch_id=row_int(batch, "id"),
        )
    aggregate = book_aggregate_lot(
        store,
        registry,
        code="AGG-1",
        facility_id=facility_id,
        label="Crushed concrete",
        aggregate_type="crushed_concrete",
        grading="fine",
        grams=2_000_000,
        fines_bp=400,
        contamination_bp=100,
        rdf_batch_id=row_int(batch, "id"),
    )
    assert aggregate["price_cents_per_kg"] == 9
    assert aggregate["total_cents"] == 19602
    assert aggregate["quality_grade"] == "construction"
    agreed = book_aggregate_lot(
        store,
        registry,
        code="AGG-2",
        facility_id=facility_id,
        label="Agreed price",
        aggregate_type="soil",
        grading="medium",
        grams=1_000_000,
        price_cents_per_kg=4,
    )
    assert agreed["total_cents"] == 4000


def seed_fines(
    store: Store,
    registry: SpecRegistry,
    facility_id: int,
    *,
    code: str = "FIN-1",
    disposal_cents_per_kg: int = 0,
) -> dict[str, object]:
    return create_record(
        store,
        registry,
        "fines-lot",
        {
            "code": code,
            "facility_id": facility_id,
            "label": "Screen fines",
            "grams": 800_000,
            "organic_bp": 4000,
            "moisture_bp": 3500,
            "disposal_cents_per_kg": disposal_cents_per_kg,
        },
    )


def test_manifest_fines_lot(store: Store, registry: SpecRegistry) -> None:
    facility_id = seed_facility(store, registry)
    lot = seed_fines(store, registry, facility_id)
    result = manifest_fines_lot(store, registry, row_int(lot, "id"))
    assert result["disposal_cents_per_kg"] == 14
    assert result["total_cents"] == 13440
    stored = get_record(store, registry, "fines-lot", row_int(lot, "id"))
    assert stored["status"] == "manifested"
    with pytest.raises(ConflictError):
        manifest_fines_lot(store, registry, row_int(lot, "id"))
    agreed = seed_fines(store, registry, facility_id, code="FIN-2", disposal_cents_per_kg=20)
    assert manifest_fines_lot(store, registry, row_int(agreed, "id"))["total_cents"] == 16000


def test_issue_calorific_test_reprices_bale(store: Store, registry: SpecRegistry) -> None:
    facility_id = seed_facility(store, registry)
    other_id = seed_facility(store, registry, code="MRF2")
    booked = book_rdf_bale(
        store,
        registry,
        code="BALE-1",
        facility_id=facility_id,
        label="Kiln bale",
        grade="standard",
        grams=1_000_000,
        volume_litres=2000,
        calorific_kj_per_kg=15000,
        moisture_bp=1000,
        chlorine_bp=40,
    )
    bale = booked["bale"]
    assert isinstance(bale, dict)
    assert booked["total_cents"] == 38000
    test = create_record(
        store,
        registry,
        "calorific-test",
        {
            "code": "CT-1",
            "facility_id": facility_id,
            "rdf_bale_id": row_int(bale, "id"),
            "label": "March sample",
            "tested_on": "2026-03-04",
            "calorific_kj_per_kg": 19000,
            "moisture_bp": 1000,
            "chlorine_bp": 40,
            "ash_bp": 1200,
        },
    )
    result = issue_calorific_test(store, registry, row_int(test, "id"))
    assert result["verdict"] == "pass"
    assert result["calorific_band"] == "premium"
    assert result["fee_cents"] == 8500
    assert result["bale_total_cents"] == 43700
    stored_bale = get_record(store, registry, "rdf-bale", row_int(bale, "id"))
    assert row_int(stored_bale, "calorific_kj_per_kg") == 19000
    assert row_int(stored_bale, "total_cents") == 43700
    assert get_record(store, registry, "calorific-test", row_int(test, "id"))["status"] == "issued"
    with pytest.raises(ConflictError):
        issue_calorific_test(store, registry, row_int(test, "id"))
    foreign = create_record(
        store,
        registry,
        "calorific-test",
        {
            "code": "CT-2",
            "facility_id": other_id,
            "rdf_bale_id": row_int(bale, "id"),
            "label": "Foreign sample",
            "tested_on": "2026-03-04",
            "calorific_kj_per_kg": 16000,
        },
    )
    with pytest.raises(ConflictError):
        issue_calorific_test(store, registry, row_int(foreign, "id"))
