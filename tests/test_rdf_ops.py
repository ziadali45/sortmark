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
