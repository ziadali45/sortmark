"""Exact tests for the shared allowlisted status-totals helper."""

from __future__ import annotations

import pytest

from sortmark.reports import status_totals
from sortmark.store import Store
from sortmark.validation import ValidationError


def test_status_totals_rejects_unknown_table(store: Store) -> None:
    with pytest.raises(ValidationError, match="unknown status totals table"):
        status_totals(store, "lab_samples; DROP TABLE lab_samples", "samples")


def test_status_totals_rejects_unlisted_column(store: Store) -> None:
    with pytest.raises(ValidationError, match="not allowlisted"):
        status_totals(store, "lab_samples", "samples", (("code", "codes"),))


def test_status_totals_rejects_bad_alias(store: Store) -> None:
    with pytest.raises(ValidationError, match="invalid count alias"):
        status_totals(store, "lab_samples", "samples; DROP")
    with pytest.raises(ValidationError, match="invalid sum alias"):
        status_totals(store, "lab_samples", "samples", (("weight_grams", "x; DROP"),))


def test_status_totals_empty_table_is_empty(store: Store) -> None:
    assert status_totals(store, "lab_samples", "samples", (("weight_grams", "weight_grams"),)) == []
