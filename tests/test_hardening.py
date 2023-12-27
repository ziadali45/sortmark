"""Atomicity, status-bypass and import-validation hardening."""

import pytest

from sortmark.cli import build_parser
from sortmark.errors import TransitionError
from sortmark.records import create_record, list_records, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record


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
