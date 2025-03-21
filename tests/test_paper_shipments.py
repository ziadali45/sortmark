"""Paper shipment dispatch, delivery, void and reject removal."""

from typing import cast

import pytest

from paper_seed import seed_base, seed_fibre_lot
from sortmark.errors import ConflictError
from sortmark.paper_dispatch import dispatch_paper_shipment
from sortmark.records import get_record, list_records, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store


def test_dispatch_prices_by_grade_and_draws_stock(store: Store, registry: SpecRegistry) -> None:
    facility_id, grade_id = seed_base(store, registry)
    lot = seed_fibre_lot(store, registry, facility_id, grade_id)
    result = dispatch_paper_shipment(
        store,
        registry,
        code="SHP-1",
        facility_id=facility_id,
        fibre_lot_id=row_int(lot, "id"),
        buyer="Board Mill",
        shipped_on="2026-02-04",
        net_g=10000000,
        moisture_bp=1200,
        prohibitives_bp=200,
        haul_cents=5000,
    )
    shipment = cast(dict[str, object], result["shipment"])
    updated_lot = cast(dict[str, object], result["fibre_lot"])
    price = cast(dict[str, int], result["price"])
    assert price["billable_g"] == 9777778
    assert price["gross_cents"] == 117333
    assert price["deduction_cents"] == 1173
    assert price["net_cents"] == 111160
    assert shipment["status"] == "dispatched"
    assert shipment["price_cents_per_tonne"] == 12000
    assert shipment["net_cents"] == 111160
    assert updated_lot["stock_g"] == 7000000
    assert updated_lot["dry_g"] == 6300000
    assert updated_lot["status"] == "available"


def test_dispatch_override_price_and_deplete_lot(store: Store, registry: SpecRegistry) -> None:
    facility_id, grade_id = seed_base(store, registry)
    lot = seed_fibre_lot(store, registry, facility_id, grade_id)
    result = dispatch_paper_shipment(
        store,
        registry,
        code="SHP-1",
        facility_id=facility_id,
        fibre_lot_id=row_int(lot, "id"),
        buyer="Board Mill",
        shipped_on="2026-02-04",
        net_g=17000000,
        moisture_bp=1000,
        price_cents_per_tonne=15000,
    )
    shipment = cast(dict[str, object], result["shipment"])
    updated_lot = cast(dict[str, object], result["fibre_lot"])
    assert shipment["gross_cents"] == 255000
    assert shipment["net_cents"] == 255000
    assert updated_lot["stock_g"] == 0
    assert updated_lot["status"] == "depleted"
    with pytest.raises(ConflictError):
        dispatch_paper_shipment(
            store,
            registry,
            code="SHP-2",
            facility_id=facility_id,
            fibre_lot_id=row_int(lot, "id"),
            buyer="Board Mill",
            shipped_on="2026-02-05",
            net_g=1,
            moisture_bp=1000,
        )


def test_dispatch_beyond_stock_rolls_back(store: Store, registry: SpecRegistry) -> None:
    facility_id, grade_id = seed_base(store, registry)
    lot = seed_fibre_lot(store, registry, facility_id, grade_id)
    with pytest.raises(ConflictError):
        dispatch_paper_shipment(
            store,
            registry,
            code="SHP-X",
            facility_id=facility_id,
            fibre_lot_id=row_int(lot, "id"),
            buyer="Board Mill",
            shipped_on="2026-02-04",
            net_g=17000001,
            moisture_bp=1000,
        )
    assert list_records(store, registry, "paper-shipment") == []
    unchanged = get_record(store, registry, "fibre-lot", row_int(lot, "id"))
    assert unchanged["stock_g"] == 17000000
