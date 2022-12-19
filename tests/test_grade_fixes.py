"""Regression tests for verified interim-grade findings."""

import pytest

from sortmark.errors import ValidationError
from sortmark.reports import status_counts
from sortmark.store import Store


def test_status_counts_rejects_unknown_table_with_typed_error(store: Store) -> None:
    with pytest.raises(ValidationError, match="unknown status table"):
        status_counts(store, "users; DROP TABLE users")
    with pytest.raises(ValidationError, match="unknown status table"):
        status_counts(store, "audit_log")


def test_status_counts_covers_new_domain_tables(store: Store) -> None:
    assert status_counts(store, "settlements") == []
    assert status_counts(store, "gate_passes") == []
    assert status_counts(store, "residue_loads") == []
