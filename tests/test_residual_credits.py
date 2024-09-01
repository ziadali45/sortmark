"""Diversion credit operations: issue, redeem, expire."""

import pytest

from sortmark.errors import ConflictError, ValidationError
from sortmark.records import get_record, list_records, row_int
from sortmark.residual import (
    expire_diversion_credit,
    issue_diversion_credit,
    redeem_diversion_credit,
)
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record
from test_residual_specs import seed_base


def issue(
    store: Store,
    registry: SpecRegistry,
    base: tuple[int, int, int, int],
    code: str = "CR-1",
    expires_on: str = "2026-12-31",
) -> dict[str, object]:
    return issue_diversion_credit(
        store,
        registry,
        code=code,
        facility_id=base[0],
        scheme="diversion-plus",
        credited_on="2026-02-01",
        diverted_kg=25000,
        rate_cents_per_tonne=3200,
        bonus_bp=500,
        expires_on=expires_on,
        stream_id=base[1],
    )


def test_issue_credit_prices_and_stores_value(store: Store, registry: SpecRegistry) -> None:
    base = seed_base(store, registry)
    result = issue(store, registry, base)
    assert result["value_cents"] == 84000
    credit = result["credit"]
    assert isinstance(credit, dict)
    assert credit["status"] == "issued"
    assert credit["value_cents"] == 84000
    assert credit["diverted_kg"] == 25000
    assert credit["expires_on"] == "2026-12-31"


def test_issue_credit_rejects_bad_dates_and_retired_stream(
    store: Store, registry: SpecRegistry
) -> None:
    base = seed_base(store, registry)
    with pytest.raises(ValidationError):
        issue(store, registry, base, expires_on="2026-01-01")
    transition_record(store, registry, "residual-stream", base[1], "retired")
    with pytest.raises(ConflictError):
        issue(store, registry, base)
    assert list_records(store, registry, "diversion-credit") == []


def test_redeem_credit_is_final(store: Store, registry: SpecRegistry) -> None:
    base = seed_base(store, registry)
    credit = issue(store, registry, base)["credit"]
    assert isinstance(credit, dict)
    credit_id = row_int(credit, "id")
    result = redeem_diversion_credit(store, registry, credit_id, redeemed_on="2026-06-15")
    redeemed = result["credit"]
    assert isinstance(redeemed, dict)
    assert redeemed["status"] == "redeemed"
    assert result["value_cents"] == 84000
    with pytest.raises(ConflictError):
        redeem_diversion_credit(store, registry, credit_id, redeemed_on="2026-06-16")
    with pytest.raises(ConflictError):
        expire_diversion_credit(store, registry, credit_id, on_date="2027-01-02")


def test_redeem_after_expiry_refused_then_expire(store: Store, registry: SpecRegistry) -> None:
    base = seed_base(store, registry)
    credit = issue(store, registry, base)["credit"]
    assert isinstance(credit, dict)
    credit_id = row_int(credit, "id")
    with pytest.raises(ConflictError):
        redeem_diversion_credit(store, registry, credit_id, redeemed_on="2027-01-01")
    stored = get_record(store, registry, "diversion-credit", credit_id)
    assert stored["status"] == "issued"
    with pytest.raises(ConflictError):
        expire_diversion_credit(store, registry, credit_id, on_date="2026-12-31")
    result = expire_diversion_credit(store, registry, credit_id, on_date="2027-01-01")
    expired = result["credit"]
    assert isinstance(expired, dict)
    assert expired["status"] == "expired"


def test_expire_credit_without_expiry_refused(store: Store, registry: SpecRegistry) -> None:
    base = seed_base(store, registry)
    credit = issue(store, registry, base, expires_on="")["credit"]
    assert isinstance(credit, dict)
    with pytest.raises(ConflictError):
        expire_diversion_credit(store, registry, row_int(credit, "id"), on_date="2027-01-01")
    result = redeem_diversion_credit(
        store, registry, row_int(credit, "id"), redeemed_on="2027-01-01"
    )
    redeemed = result["credit"]
    assert isinstance(redeemed, dict)
    assert redeemed["status"] == "redeemed"
