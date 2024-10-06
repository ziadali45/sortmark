"""Offset credit purchase, retirement and voiding, exact values."""

import pytest

from carbon_seed import seed_credit, seed_facility, seed_inventory
from sortmark.carbon import purchase_offset_credit, retire_offsets, void_offset_retirement
from sortmark.errors import ConflictError, ValidationError
from sortmark.records import get_record, list_records, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store


def test_purchase_prices_whole_quantity(store: Store, registry: SpecRegistry) -> None:
    facility_id = seed_facility(store, registry)
    result = purchase_offset_credit(
        store,
        registry,
        code="OFF1",
        facility_id=facility_id,
        label="Woodland credits",
        registry_name="Registry A",
        vintage_year=2025,
        quantity_kg=100000,
        price_cents_per_tonne=2500,
        purchased_on="2026-02-01",
        expires_on="2031-02-01",
    )
    assert result["total_cost_cents"] == 250000
    assert result["balance_kg"] == 100000
    credit = result["credit"]
    assert isinstance(credit, dict)
    assert credit["registry"] == "Registry A"
    assert credit["vintage_year"] == 2025
    assert credit["retired_kg"] == 0
    assert credit["status"] == "held"


def test_purchase_refuses_dead_or_empty_credit(store: Store, registry: SpecRegistry) -> None:
    facility_id = seed_facility(store, registry)
    with pytest.raises(ValidationError):
        purchase_offset_credit(
            store,
            registry,
            code="OFF1",
            facility_id=facility_id,
            label="Expired",
            registry_name="Registry A",
            vintage_year=2020,
            quantity_kg=1000,
            price_cents_per_tonne=2500,
            purchased_on="2026-02-01",
            expires_on="2026-01-01",
        )
    with pytest.raises(ValidationError):
        purchase_offset_credit(
            store,
            registry,
            code="OFF2",
            facility_id=facility_id,
            label="Empty",
            registry_name="Registry A",
            vintage_year=2025,
            quantity_kg=0,
            price_cents_per_tonne=2500,
            purchased_on="2026-02-01",
        )
    assert list_records(store, registry, "offset-credit") == []


def test_retire_partial_then_full(store: Store, registry: SpecRegistry) -> None:
    facility_id = seed_facility(store, registry)
    inventory_id = seed_inventory(store, registry, facility_id)
    credit_id = seed_credit(store, registry, facility_id)
    first = retire_offsets(
        store,
        registry,
        credit_id,
        code="RET1",
        retired_on="2026-03-01",
        quantity_kg=40000,
        beneficiary="North Plant",
        reason="2026 inventory",
        inventory_id=inventory_id,
    )
    assert first["retired_kg"] == 40000
    assert first["balance_kg"] == 60000
    assert first["retirement_share_bp"] == 4000
    # 40 tonnes at the 2500 cent purchase price.
    assert first["retired_value_cents"] == 100000
    credit = get_record(store, registry, "offset-credit", credit_id)
    assert credit["status"] == "partially_retired"
    assert credit["retired_kg"] == 40000
    second = retire_offsets(
        store,
        registry,
        credit_id,
        code="RET2",
        retired_on="2026-04-01",
        quantity_kg=60000,
        beneficiary="North Plant",
        reason="2026 inventory",
        inventory_id=inventory_id,
    )
    assert second["balance_kg"] == 0
    assert second["retirement_share_bp"] == 10000
    credit = get_record(store, registry, "offset-credit", credit_id)
    assert credit["status"] == "fully_retired"
    with pytest.raises(ConflictError):
        retire_offsets(
            store,
            registry,
            credit_id,
            code="RET3",
            retired_on="2026-05-01",
            quantity_kg=1,
            beneficiary="North Plant",
            reason="too much",
        )
    retirements = list_records(store, registry, "offset-retirement")
    assert [row["code"] for row in retirements] == ["RET1", "RET2"]


def test_retire_past_balance_leaves_no_row(store: Store, registry: SpecRegistry) -> None:
    facility_id = seed_facility(store, registry)
    credit_id = seed_credit(store, registry, facility_id, quantity_kg=50000)
    with pytest.raises(ConflictError):
        retire_offsets(
            store,
            registry,
            credit_id,
            code="RET1",
            retired_on="2026-03-01",
            quantity_kg=50001,
            beneficiary="North Plant",
            reason="over",
        )
    assert list_records(store, registry, "offset-retirement") == []
    credit = get_record(store, registry, "offset-credit", credit_id)
    assert credit["retired_kg"] == 0
    assert credit["status"] == "held"


def test_retire_after_expiry_refused(store: Store, registry: SpecRegistry) -> None:
    facility_id = seed_facility(store, registry)
    credit_id = seed_credit(store, registry, facility_id, expires_on="2026-12-31")
    on_expiry = retire_offsets(
        store,
        registry,
        credit_id,
        code="RET1",
        retired_on="2026-12-31",
        quantity_kg=10000,
        beneficiary="North Plant",
        reason="last day",
    )
    assert on_expiry["balance_kg"] == 90000
    with pytest.raises(ConflictError):
        retire_offsets(
            store,
            registry,
            credit_id,
            code="RET2",
            retired_on="2027-01-01",
            quantity_kg=10000,
            beneficiary="North Plant",
            reason="too late",
        )
    credit = get_record(store, registry, "offset-credit", credit_id)
    assert credit["retired_kg"] == 10000


def test_void_retirement_restores_balance(store: Store, registry: SpecRegistry) -> None:
    facility_id = seed_facility(store, registry)
    credit_id = seed_credit(store, registry, facility_id)
    retired = retire_offsets(
        store,
        registry,
        credit_id,
        code="RET1",
        retired_on="2026-03-01",
        quantity_kg=100000,
        beneficiary="North Plant",
        reason="all of it",
    )
    retirement = retired["retirement"]
    assert isinstance(retirement, dict)
    credit = get_record(store, registry, "offset-credit", credit_id)
    assert credit["status"] == "fully_retired"
    voided = void_offset_retirement(store, registry, row_int(retirement, "id"))
    assert voided["retired_kg"] == 0
    assert voided["balance_kg"] == 100000
    credit = get_record(store, registry, "offset-credit", credit_id)
    assert credit["status"] == "held"
    assert credit["retired_kg"] == 0
    stored = get_record(store, registry, "offset-retirement", row_int(retirement, "id"))
    assert stored["status"] == "void"
    with pytest.raises(ConflictError):
        void_offset_retirement(store, registry, row_int(retirement, "id"))


def test_void_one_of_two_retirements(store: Store, registry: SpecRegistry) -> None:
    facility_id = seed_facility(store, registry)
    credit_id = seed_credit(store, registry, facility_id)
    retire_offsets(
        store,
        registry,
        credit_id,
        code="RET1",
        retired_on="2026-03-01",
        quantity_kg=40000,
        beneficiary="North Plant",
        reason="first",
    )
    second = retire_offsets(
        store,
        registry,
        credit_id,
        code="RET2",
        retired_on="2026-04-01",
        quantity_kg=60000,
        beneficiary="North Plant",
        reason="second",
    )
    retirement = second["retirement"]
    assert isinstance(retirement, dict)
    voided = void_offset_retirement(store, registry, row_int(retirement, "id"))
    assert voided["retired_kg"] == 40000
    assert voided["balance_kg"] == 60000
    credit = get_record(store, registry, "offset-credit", credit_id)
    assert credit["status"] == "partially_retired"


def test_duplicate_retirement_code_rolls_back(store: Store, registry: SpecRegistry) -> None:
    facility_id = seed_facility(store, registry)
    credit_id = seed_credit(store, registry, facility_id)
    retire_offsets(
        store,
        registry,
        credit_id,
        code="RET1",
        retired_on="2026-03-01",
        quantity_kg=40000,
        beneficiary="North Plant",
        reason="first",
    )
    with pytest.raises(ConflictError):
        retire_offsets(
            store,
            registry,
            credit_id,
            code="RET1",
            retired_on="2026-04-01",
            quantity_kg=10000,
            beneficiary="North Plant",
            reason="duplicate code",
        )
    credit = get_record(store, registry, "offset-credit", credit_id)
    assert credit["retired_kg"] == 40000
    assert credit["status"] == "partially_retired"
    retirements = list_records(store, registry, "offset-retirement")
    assert [row["code"] for row in retirements] == ["RET1"]


def test_retire_against_foreign_inventory_refused(store: Store, registry: SpecRegistry) -> None:
    facility_id = seed_facility(store, registry)
    other_id = seed_facility(store, registry, code="MRF2")
    foreign_inventory = seed_inventory(store, registry, other_id, code="INV2")
    credit_id = seed_credit(store, registry, facility_id)
    with pytest.raises(ConflictError):
        retire_offsets(
            store,
            registry,
            credit_id,
            code="RET1",
            retired_on="2026-03-01",
            quantity_kg=10000,
            beneficiary="Other Plant",
            reason="wrong site",
            inventory_id=foreign_inventory,
        )
    assert list_records(store, registry, "offset-retirement") == []
    credit = get_record(store, registry, "offset-credit", credit_id)
    assert credit["retired_kg"] == 0
    assert credit["status"] == "held"
