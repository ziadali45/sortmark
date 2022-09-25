import pytest

from sortmark.errors import ConflictError, TransitionError, ValidationError
from sortmark.records import create_record, get_by_code, list_records
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record, update_record


def make_facility(store: Store, registry: SpecRegistry) -> dict[str, object]:
    return create_record(
        store,
        registry,
        "facility",
        {"code": "mrf1", "name": "North Plant", "city": "Leeds"},
    )


def test_facility_create_normalises_code(store: Store, registry: SpecRegistry) -> None:
    facility = make_facility(store, registry)
    assert facility["code"] == "MRF1"
    assert facility["status"] == "active"
    assert get_by_code(store, registry, "facility", "mrf1")["id"] == facility["id"]


def test_duplicate_code_conflicts(store: Store, registry: SpecRegistry) -> None:
    make_facility(store, registry)
    with pytest.raises(ConflictError):
        make_facility(store, registry)


def test_material_defaults(store: Store, registry: SpecRegistry) -> None:
    material = create_record(
        store,
        registry,
        "material",
        {"code": "PET", "name": "PET bottles", "category": "plastic"},
    )
    assert material["target_contamination_bp"] == 500
    assert material["reject_contamination_bp"] == 2500
    assert material["price_cents_per_tonne"] == 0


def test_material_bad_category(store: Store, registry: SpecRegistry) -> None:
    with pytest.raises(ValidationError, match="category"):
        create_record(
            store,
            registry,
            "material",
            {"code": "X", "name": "X", "category": "unobtainium"},
        )


def test_line_requires_real_facility(store: Store, registry: SpecRegistry) -> None:
    with pytest.raises(ValidationError, match="facility_id"):
        create_record(
            store,
            registry,
            "line",
            {
                "code": "L1",
                "facility_id": 99,
                "name": "Line 1",
                "capacity_kg_per_hour": 5000,
            },
        )


def test_facility_transition_rules(store: Store, registry: SpecRegistry) -> None:
    facility = make_facility(store, registry)
    fid = int(str(facility["id"]))
    suspended = transition_record(store, registry, "facility", fid, "suspended")
    assert suspended["status"] == "suspended"
    closed = transition_record(store, registry, "facility", fid, "closed")
    assert closed["status"] == "closed"
    with pytest.raises(TransitionError, match="closed -> active"):
        transition_record(store, registry, "facility", fid, "active")


def test_update_and_list_filter(store: Store, registry: SpecRegistry) -> None:
    facility = make_facility(store, registry)
    updated = update_record(store, registry, "facility", int(str(facility["id"])), {"city": "York"})
    assert updated["city"] == "York"
    rows = list_records(store, registry, "facility", filters={"city": "York"})
    assert [row["code"] for row in rows] == ["MRF1"]
    assert list_records(store, registry, "facility", filters={"city": "Hull"}) == []
