"""Regression tests for verified interim-grade findings."""

import pytest

from sortmark.app import build_registry
from sortmark.errors import TransitionError, ValidationError
from sortmark.records import create_record
from sortmark.reports import status_counts
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transfer import import_data
from sortmark.transitions import transition_record, update_record


def test_status_counts_rejects_unknown_table_with_typed_error(store: Store) -> None:
    with pytest.raises(ValidationError, match="unknown status table"):
        status_counts(store, "users; DROP TABLE users")
    with pytest.raises(ValidationError, match="unknown status table"):
        status_counts(store, "audit_log")


def test_status_counts_covers_new_domain_tables(store: Store) -> None:
    assert status_counts(store, "settlements") == []
    assert status_counts(store, "gate_passes") == []
    assert status_counts(store, "residue_loads") == []


def test_update_cannot_bypass_status_machine(store: Store, registry: SpecRegistry) -> None:
    facility = create_record(
        store,
        registry,
        "facility",
        {"code": "MRF1", "name": "North", "city": "Leeds"},
    )
    facility_id = int(str(facility["id"]))
    with pytest.raises(TransitionError, match="via transition"):
        update_record(store, registry, "facility", facility_id, {"status": "closed"})
    renamed = update_record(store, registry, "facility", facility_id, {"name": "North 2"})
    assert renamed["name"] == "North 2"
    assert renamed["status"] == "active"
    closed = transition_record(store, registry, "facility", facility_id, "closed")
    assert closed["status"] == "closed"
    assert build_registry().names()[0] == "facility"


def test_import_rejects_caller_supplied_columns(store: Store, registry: SpecRegistry) -> None:
    payload: dict[str, object] = {
        "format": "sortmark-export-1",
        "tables": {
            "facilities": [
                {
                    "id": 1,
                    "code": "MRF1",
                    "name": "North",
                    "city": "Leeds",
                    "status": "active",
                    "evil_column": "x",
                }
            ]
        },
    }
    with pytest.raises(ValidationError, match="unknown column"):
        import_data(store, registry, payload)


def test_import_runs_field_validators(store: Store, registry: SpecRegistry) -> None:
    payload: dict[str, object] = {
        "format": "sortmark-export-1",
        "tables": {
            "facilities": [
                {
                    "id": 1,
                    "code": "not a code!",
                    "name": "North",
                    "city": "Leeds",
                    "status": "active",
                }
            ]
        },
    }
    with pytest.raises(ValidationError, match="code must match"):
        import_data(store, registry, payload)
    good: dict[str, object] = {
        "format": "sortmark-export-1",
        "tables": {
            "facilities": [
                {
                    "id": 7,
                    "code": "mrf7",
                    "name": " South ",
                    "city": "Hull",
                    "permit_ref": "",
                    "status": "active",
                    "created_at": "2026-12-25 10:00:00",
                }
            ]
        },
    }
    assert import_data(store, registry, good) == {"facilities": 1}
    row = store.query_one("SELECT code, name FROM facilities WHERE id = 7")
    assert row == {"code": "MRF7", "name": "South"}
