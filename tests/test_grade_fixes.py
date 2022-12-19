"""Regression tests for verified interim-grade findings."""

import pytest

from sortmark.app import build_registry
from sortmark.errors import TransitionError, ValidationError
from sortmark.records import create_record
from sortmark.reports import status_counts
from sortmark.specs import SpecRegistry
from sortmark.store import Store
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
