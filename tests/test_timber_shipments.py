"""Biomass and mulch shipment dispatch, void and delivery."""

from typing import cast

import pytest

from sortmark.errors import ConflictError, ValidationError
from sortmark.records import get_record, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.timber_dispatch import (
    deliver_biomass_shipment,
    dispatch_biomass_shipment,
    void_biomass_shipment,
)
from timber_seed import seed_base, seed_stock_lots


def test_dispatch_chip_shipment_exact_price_and_energy(
    store: Store, registry: SpecRegistry
) -> None:
    facility_id, source_id = seed_base(store, registry)
    chip_lot, _ = seed_stock_lots(store, registry, facility_id, source_id)
    result = dispatch_biomass_shipment(
        store,
        registry,
        code="SHP-1",
        facility_id=facility_id,
        product="chip",
        stock_lot_id=row_int(chip_lot, "id"),
        buyer="Energy Plant",
        shipped_on="2026-02-04",
        net_g=10000000,
        moisture_bp=2000,
        contamination_bp=100,
        haul_cents=5000,
    )
    shipment = cast(dict[str, object], result["shipment"])
    price = cast(dict[str, int], result["price"])
    assert price["billable_g"] == 10000000
    assert price["dry_g"] == 8000000
    assert price["gross_cents"] == 90000
    assert price["net_cents"] == 85000
    assert result["energy_mj"] == 141120
    assert result["energy_cents"] == 84672
    assert shipment["status"] == "dispatched"
    assert shipment["energy_mj"] == 141120
    assert shipment["ash_bp"] == 200
    lot = get_record(store, registry, "chip-lot", row_int(chip_lot, "id"))
    assert lot["stock_g"] == 4000000
    assert lot["dry_g"] == 3200000
    assert lot["status"] == "available"


def test_dispatch_mulch_shipment_priced_at_mulch_rate(
    store: Store, registry: SpecRegistry
) -> None:
    facility_id, source_id = seed_base(store, registry)
    _, mulch_lot = seed_stock_lots(store, registry, facility_id, source_id)
    result = dispatch_biomass_shipment(
        store,
        registry,
        code="SHP-M",
        facility_id=facility_id,
        product="mulch",
        stock_lot_id=row_int(mulch_lot, "id"),
        buyer="Garden Centre",
        shipped_on="2026-02-04",
        net_g=4000000,
        moisture_bp=2000,
        contamination_bp=1500,
        haul_cents=4000,
    )
    price = cast(dict[str, int], result["price"])
    assert price["gross_cents"] == 64000
    assert price["deduction_cents"] == 6400
    assert price["net_cents"] == 53600
    assert result["energy_mj"] == 0
    assert result["energy_cents"] == 0
    lot = get_record(store, registry, "mulch-lot", row_int(mulch_lot, "id"))
    assert lot["stock_g"] == 0
    assert lot["status"] == "depleted"


def test_dispatch_guards(store: Store, registry: SpecRegistry) -> None:
    facility_id, source_id = seed_base(store, registry)
    chip_lot, _ = seed_stock_lots(store, registry, facility_id, source_id)
    with pytest.raises(ConflictError):
        dispatch_biomass_shipment(
            store,
            registry,
            code="SHP-X",
            facility_id=facility_id,
            product="chip",
            stock_lot_id=row_int(chip_lot, "id"),
            buyer="Energy Plant",
            shipped_on="2026-02-04",
            net_g=14000001,
            moisture_bp=2000,
        )
    with pytest.raises(ValidationError):
        dispatch_biomass_shipment(
            store,
            registry,
            code="SHP-Y",
            facility_id=facility_id,
            product="pellets",
            stock_lot_id=row_int(chip_lot, "id"),
            buyer="Energy Plant",
            shipped_on="2026-02-04",
            net_g=1000000,
            moisture_bp=2000,
        )
    lot = get_record(store, registry, "chip-lot", row_int(chip_lot, "id"))
    assert lot["stock_g"] == 14000000
