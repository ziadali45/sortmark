from collections.abc import Iterator
from pathlib import Path

import pytest

from sortmark.app import all_migrations, build_registry
from sortmark.domain_contracts import CONTRACT_SPECS, register_contracts
from sortmark.errors import TransitionError, ValidationError
from sortmark.records import create_record, get_by_code, list_records
from sortmark.schema_contracts import CONTRACT_MIGRATIONS
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record, update_record


@pytest.fixture()
def registry() -> SpecRegistry:
    reg = build_registry()
    register_contracts(reg)
    return reg


@pytest.fixture()
def store(tmp_path: Path) -> Iterator[Store]:
    opened = Store(tmp_path / "contracts.db")
    opened.migrate((*all_migrations(), *CONTRACT_MIGRATIONS))
    yield opened
    opened.close()


def seed_base(store: Store, registry: SpecRegistry) -> dict[str, int]:
    """Facility, material, buyer and supplier parties."""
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
    rival = create_record(
        store,
        registry,
        "party",
        {"code": "BUYER2", "name": "CycleWorks", "kind": "buyer"},
    )
    return {
        "facility_id": int(str(facility["id"])),
        "material_id": int(str(material["id"])),
        "buyer_id": int(str(buyer["id"])),
        "rival_id": int(str(rival["id"])),
    }


def seed_contract(
    store: Store, registry: SpecRegistry, ids: dict[str, int], code: str = "CON1"
) -> dict[str, object]:
    return create_record(
        store,
        registry,
        "contract",
        {
            "code": code,
            "party_id": ids["buyer_id"],
            "material_id": ids["material_id"],
            "price_cents_per_tonne": 13200,
            "min_kg_per_month": 40000,
            "starts_on": "2027-01-01",
            "ends_on": "2027-12-31",
        },
    )


def seed_tender(
    store: Store, registry: SpecRegistry, ids: dict[str, int], code: str = "TEN1"
) -> dict[str, object]:
    return create_record(
        store,
        registry,
        "tender",
        {
            "code": code,
            "facility_id": ids["facility_id"],
            "material_id": ids["material_id"],
            "title": "PET offtake 2027",
            "estimated_kg": 480000,
            "opens_on": "2026-11-01",
            "closes_on": "2026-11-30",
        },
    )


def test_contract_specs_register_without_duplicates(registry: SpecRegistry) -> None:
    names = [spec.name for spec in CONTRACT_SPECS]
    assert names == [
        "tender",
        "tender-bid",
        "contract-line",
        "contract-amendment",
        "contract-milestone",
        "price-review",
        "service-credit",
    ]
    # The stock-domain contract is referenced, never re-registered.
    assert registry.names().count("contract") == 1
    with pytest.raises(ValueError, match="duplicate entity spec tender"):
        register_contracts(registry)


def test_contract_migrations_apply_once(store: Store) -> None:
    assert [version for version, _ in CONTRACT_MIGRATIONS] == [30, 31, 32]
    applied = store.applied_migrations()
    assert applied[-3:] == [30, 31, 32]
    assert store.migrate(CONTRACT_MIGRATIONS) == []
    tables = store.table_names()
    for table in (
        "tenders",
        "tender_bids",
        "contract_lines",
        "contract_amendments",
        "contract_milestones",
        "price_reviews",
        "service_credits",
    ):
        assert table in tables
    assert store.integrity_check() == "ok"
    assert store.foreign_key_violations() == []


def test_tender_defaults_and_lifecycle(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    tender = seed_tender(store, registry, ids)
    assert tender["status"] == "draft"
    assert tender["kind"] == "offtake"
    assert tender["price_weight_bp"] == 6000
    assert tender["quality_weight_bp"] == 2500
    assert tender["service_weight_bp"] == 1500
    assert tender["awarded_contract_id"] is None
    tender_id = int(str(tender["id"]))
    with pytest.raises(TransitionError):
        transition_record(store, registry, "tender", tender_id, "awarded")
    opened = transition_record(store, registry, "tender", tender_id, "open")
    assert opened["status"] == "open"
    evaluating = transition_record(store, registry, "tender", tender_id, "evaluating")
    assert evaluating["status"] == "evaluating"
    assert get_by_code(store, registry, "tender", "ten1")["id"] == tender_id


def test_tender_validation_rejects_bad_values(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    base = {
        "code": "TEN9",
        "facility_id": ids["facility_id"],
        "material_id": ids["material_id"],
        "title": "Glass offtake",
        "opens_on": "2026-11-01",
        "closes_on": "2026-11-30",
    }
    with pytest.raises(ValidationError):
        create_record(store, registry, "tender", {**base, "kind": "auction"})
    with pytest.raises(ValidationError):
        create_record(store, registry, "tender", {**base, "price_weight_bp": 10001})
    with pytest.raises(ValidationError):
        create_record(store, registry, "tender", {**base, "estimated_kg": -1})
    with pytest.raises(ValidationError):
        create_record(store, registry, "tender", {**base, "facility_id": 9999})
    with pytest.raises(ValidationError):
        create_record(store, registry, "tender", {**base, "closes_on": "30-11-2026"})


def test_bid_defaults_ordering_and_transitions(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    tender = seed_tender(store, registry, ids)
    tender_id = int(str(tender["id"]))
    cheap = create_record(
        store,
        registry,
        "tender-bid",
        {
            "code": "BID1",
            "tender_id": tender_id,
            "party_id": ids["buyer_id"],
            "price_cents_per_tonne": 12000,
            "offered_kg": 480000,
            "quality_score_bp": 8000,
            "service_score_bp": 7000,
            "submitted_on": "2026-11-15",
        },
    )
    assert cheap["status"] == "submitted"
    assert cheap["price_score_bp"] == 0
    assert cheap["total_score_bp"] == 0
    assert cheap["valid_until"] == ""
    create_record(
        store,
        registry,
        "tender-bid",
        {
            "code": "BID2",
            "tender_id": tender_id,
            "party_id": ids["rival_id"],
            "price_cents_per_tonne": 13500,
            "offered_kg": 500000,
            "quality_score_bp": 9000,
            "service_score_bp": 8500,
            "total_score_bp": 9100,
            "submitted_on": "2026-11-16",
        },
    )
    listed = list_records(store, registry, "tender-bid", filters={"tender_id": tender_id})
    assert [row["code"] for row in listed] == ["BID2", "BID1"]
    bid_id = int(str(cheap["id"]))
    shortlisted = transition_record(store, registry, "tender-bid", bid_id, "shortlisted")
    assert shortlisted["status"] == "shortlisted"
    with pytest.raises(TransitionError):
        transition_record(store, registry, "tender-bid", bid_id, "submitted")
    with pytest.raises(TransitionError):
        update_record(store, registry, "tender-bid", bid_id, {"status": "won"})


def seed_line(
    store: Store, registry: SpecRegistry, ids: dict[str, int], contract_id: int
) -> dict[str, object]:
    return create_record(
        store,
        registry,
        "contract-line",
        {
            "code": "LINE1",
            "contract_id": contract_id,
            "material_id": ids["material_id"],
            "facility_id": ids["facility_id"],
            "committed_kg": 480000,
            "price_cents_per_tonne": 13200,
            "starts_on": "2027-01-01",
            "ends_on": "2027-12-31",
        },
    )


def test_contract_line_defaults_and_transitions(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    contract = seed_contract(store, registry, ids)
    line = seed_line(store, registry, ids, int(str(contract["id"])))
    assert line["status"] == "pending"
    assert line["delivered_kg"] == 0
    line_id = int(str(line["id"]))
    with pytest.raises(TransitionError):
        transition_record(store, registry, "contract-line", line_id, "fulfilled")
    active = transition_record(store, registry, "contract-line", line_id, "active")
    assert active["status"] == "active"
    with pytest.raises(ValidationError):
        create_record(
            store,
            registry,
            "contract-line",
            {
                "code": "LINE9",
                "contract_id": 9999,
                "material_id": ids["material_id"],
                "starts_on": "2027-01-01",
                "ends_on": "2027-12-31",
            },
        )


def test_amendment_defaults_and_transitions(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    contract = seed_contract(store, registry, ids)
    amendment = create_record(
        store,
        registry,
        "contract-amendment",
        {
            "code": "AMD1",
            "contract_id": int(str(contract["id"])),
            "kind": "insurance_renewal",
            "summary": "Public liability cover renewed",
            "effective_on": "2027-01-01",
            "insurance_expires_on": "2027-12-31",
        },
    )
    assert amendment["status"] == "draft"
    assert amendment["signed_on"] == ""
    assert amendment["line_id"] is None
    assert amendment["delta_kg"] == 0
    amendment_id = int(str(amendment["id"]))
    with pytest.raises(TransitionError):
        transition_record(store, registry, "contract-amendment", amendment_id, "applied")
    signed = transition_record(store, registry, "contract-amendment", amendment_id, "signed")
    assert signed["status"] == "signed"
    applied = transition_record(store, registry, "contract-amendment", amendment_id, "applied")
    assert applied["status"] == "applied"
    with pytest.raises(TransitionError):
        transition_record(store, registry, "contract-amendment", amendment_id, "void")


def test_milestone_review_and_credit_specs(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    contract = seed_contract(store, registry, ids)
    contract_id = int(str(contract["id"]))
    milestone = create_record(
        store,
        registry,
        "contract-milestone",
        {
            "code": "MS1",
            "contract_id": contract_id,
            "title": "Q1 volume",
            "due_on": "2027-03-31",
            "target_kg": 120000,
            "credit_rate_bp": 500,
            "late_rate_bp_per_day": 25,
        },
    )
    assert milestone["status"] == "pending"
    assert milestone["achieved_kg"] == 0
    assert milestone["line_id"] is None
    review = create_record(
        store,
        registry,
        "price-review",
        {
            "code": "REV1",
            "contract_id": contract_id,
            "reviewed_on": "2027-04-01",
            "effective_on": "2027-04-01",
            "old_price_cents_per_tonne": 13200,
            "index_movement_bp": 420,
            "cap_bp": 300,
            "floor_bp": 200,
        },
    )
    assert review["status"] == "draft"
    assert review["price_index_id"] is None
    assert review["new_price_cents_per_tonne"] == 0
    credit = create_record(
        store,
        registry,
        "service-credit",
        {
            "code": "CR1",
            "contract_id": contract_id,
            "milestone_id": int(str(milestone["id"])),
            "basis_cents": 158400,
            "rate_bp": 500,
            "amount_cents": 7920,
            "issued_on": "2027-04-05",
        },
    )
    assert credit["status"] == "accrued"
    assert credit["kind"] == "shortfall"
    credit_id = int(str(credit["id"]))
    with pytest.raises(TransitionError):
        transition_record(store, registry, "service-credit", credit_id, "applied")
    issued = transition_record(store, registry, "service-credit", credit_id, "issued")
    assert issued["status"] == "issued"
