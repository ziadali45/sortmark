"""Atomicity, status-bypass and import-validation hardening."""

from pathlib import Path

import pytest

from sortmark.cli import build_parser
from sortmark.errors import (
    IntegrityError,
    NotFoundError,
    SortmarkError,
    TransitionError,
    ValidationError,
)
from sortmark.records import create_record, get_record, list_records, row_int
from sortmark.specs import EntitySpec, SpecRegistry
from sortmark.store import Store
from sortmark.transfer import import_data, read_import
from sortmark.transitions import transition_record, update_record


def seed_facility(store: Store, registry: SpecRegistry) -> int:
    facility = create_record(
        store, registry, "facility", {"code": "MRF1", "name": "North", "city": "Leeds"}
    )
    return row_int(facility, "id")


def test_create_cannot_start_in_a_later_status(store: Store, registry: SpecRegistry) -> None:
    facility_id = seed_facility(store, registry)
    with pytest.raises(TransitionError, match="starts as active"):
        create_record(
            store,
            registry,
            "facility",
            {"code": "MRF2", "name": "South", "city": "Hull", "status": "closed"},
        )
    assert [row["code"] for row in list_records(store, registry, "facility")] == ["MRF1"]
    user = create_record(
        store,
        registry,
        "user",
        {
            "code": "ADA",
            "name": "Ada Fitter",
            "email": "ada@example.com",
            "facility_id": facility_id,
            "status": "invited",
        },
    )
    assert user["status"] == "invited"
    active = transition_record(store, registry, "user", row_int(user, "id"), "active")
    assert active["status"] == "active"


def test_create_cannot_skip_a_gated_lifecycle(store: Store, registry: SpecRegistry) -> None:
    facility_id = seed_facility(store, registry)
    schedule = create_record(
        store,
        registry,
        "service-schedule",
        {
            "code": "CLN1",
            "facility_id": facility_id,
            "area": "hall",
            "starts_on": "2027-01-04",
            "next_due_on": "2027-01-04",
        },
    )
    with pytest.raises(TransitionError, match="starts as scheduled"):
        create_record(
            store,
            registry,
            "service-visit",
            {
                "code": "CLN-1",
                "schedule_id": row_int(schedule, "id"),
                "due_on": "2027-01-04",
                "status": "completed",
            },
        )
    assert list_records(store, registry, "service-visit") == []


def test_entity_add_has_no_status_flag() -> None:
    parser = build_parser()
    with pytest.raises(SystemExit):
        parser.parse_args(
            ["facility", "add", "--code", "X1", "--name", "X", "--city", "Y", "--status", "closed"]
        )
    args = parser.parse_args(["facility", "add", "--code", "X1", "--name", "X", "--city", "Y"])
    assert args.command == "facility"
    assert args.action == "add"


def test_transition_rolls_back_with_outer_transaction(store: Store, registry: SpecRegistry) -> None:
    facility_id = seed_facility(store, registry)
    with pytest.raises(RuntimeError, match="abort"), store.transaction():
        transition_record(store, registry, "facility", facility_id, "closed")
        raise RuntimeError("abort")
    assert get_record(store, registry, "facility", facility_id)["status"] == "active"
    closed = transition_record(store, registry, "facility", facility_id, "closed")
    assert closed["status"] == "closed"
    with pytest.raises(TransitionError, match="closed -> closed"):
        transition_record(store, registry, "facility", facility_id, "closed")


def test_update_missing_record_is_typed_not_found(store: Store, registry: SpecRegistry) -> None:
    seed_facility(store, registry)
    with pytest.raises(NotFoundError, match="facility 9999 not found"):
        update_record(store, registry, "facility", 9999, {"city": "Hull"})
    with pytest.raises(NotFoundError, match="facility 9999 not found"):
        transition_record(store, registry, "facility", 9999, "closed")


def test_unknown_entity_and_field_are_typed_errors(registry: SpecRegistry) -> None:
    with pytest.raises(ValidationError, match="unknown entity widget"):
        registry.get("widget")
    with pytest.raises(ValidationError, match="facility has no field altitude"):
        registry.get("facility").field("altitude")
    duplicate = EntitySpec(name="facility", table="facilities", fields=())
    with pytest.raises(ValidationError, match="duplicate entity spec facility"):
        registry.register(duplicate)
    assert issubclass(ValidationError, SortmarkError)
    assert issubclass(SortmarkError, ValueError)
    assert ValidationError("bad").to_dict() == {"error": "validation_error", "message": "bad"}


def test_list_records_rejects_negative_paging(store: Store, registry: SpecRegistry) -> None:
    seed_facility(store, registry)
    with pytest.raises(ValidationError, match="limit must be a non-negative integer"):
        list_records(store, registry, "facility", limit=-1)
    with pytest.raises(ValidationError, match="offset must be a non-negative integer"):
        list_records(store, registry, "facility", offset=-5)
    with pytest.raises(ValidationError, match="facility has no field altitude"):
        list_records(store, registry, "facility", filters={"altitude": 3})
    assert list_records(store, registry, "facility", limit=0) == []


def facility_payload(rows: list[dict[str, object]]) -> dict[str, object]:
    return {"format": "sortmark-export-1", "tables": {"facilities": rows}}


def test_import_rejects_missing_and_null_required_columns(
    store: Store, registry: SpecRegistry
) -> None:
    seed_facility(store, registry)
    with pytest.raises(ValidationError, match="missing required column"):
        import_data(store, registry, facility_payload([{"id": 7, "code": "MRF7", "name": "East"}]))
    with pytest.raises(ValidationError, match=r"facilities\.city must not be null"):
        import_data(
            store,
            registry,
            facility_payload([{"id": 7, "code": "MRF7", "name": "East", "city": None}]),
        )
    rows = list_records(store, registry, "facility")
    assert [(row["code"], row["city"]) for row in rows] == [("MRF1", "Leeds")]


def test_import_duplicate_code_is_typed_and_atomic(store: Store, registry: SpecRegistry) -> None:
    seed_facility(store, registry)
    duplicate = [
        {"id": 7, "code": "MRF7", "name": "East", "city": "York"},
        {"id": 8, "code": "MRF7", "name": "West", "city": "Hull"},
    ]
    with pytest.raises(IntegrityError, match="import into facilities failed"):
        import_data(store, registry, facility_payload(duplicate))
    rows = list_records(store, registry, "facility")
    assert [(row["code"], row["city"]) for row in rows] == [("MRF1", "Leeds")]


def test_read_import_bad_file_is_typed(
    store: Store, registry: SpecRegistry, tmp_path: Path
) -> None:
    broken = tmp_path / "broken.json"
    broken.write_text("{not json", encoding="utf-8")
    with pytest.raises(ValidationError, match="is not valid JSON"):
        read_import(store, registry, broken)
    with pytest.raises(ValidationError, match="cannot read import file"):
        read_import(store, registry, tmp_path / "absent.json")
    listed = tmp_path / "listed.json"
    listed.write_text("[1, 2]", encoding="utf-8")
    with pytest.raises(ValidationError, match="must contain a JSON object"):
        read_import(store, registry, listed)
