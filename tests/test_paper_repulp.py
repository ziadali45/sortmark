"""Pulper charging and repulp run operations."""

from typing import cast

import pytest

from paper_seed import seed_bale, seed_base
from sortmark.errors import ConflictError, ValidationError
from sortmark.paper_ops import charge_pulper_batch, run_repulp, void_pulper_batch
from sortmark.records import get_record, list_records, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store


def charge(store: Store, registry: SpecRegistry, facility_id: int, bale_id: int) -> int:
    result = charge_pulper_batch(
        store,
        registry,
        code="PULP-1",
        facility_id=facility_id,
        bale_id=bale_id,
        charged_on="2026-02-02",
        operator="ruth",
        water_litres=90000,
    )
    batch = cast(dict[str, object], result["batch"])
    return row_int(batch, "id")


def test_charge_bale_moves_to_pulped(store: Store, registry: SpecRegistry) -> None:
    facility_id, grade_id = seed_base(store, registry)
    bale = seed_bale(store, registry, facility_id, grade_id)
    result = charge_pulper_batch(
        store,
        registry,
        code="PULP-1",
        facility_id=facility_id,
        bale_id=row_int(bale, "id"),
        charged_on="2026-02-02",
        operator="ruth",
        water_litres=90000,
    )
    batch = cast(dict[str, object], result["batch"])
    charged_bale = cast(dict[str, object], result["bale"])
    assert result["consistency_bp"] == 1666
    assert batch["status"] == "charged"
    assert batch["input_g"] == 20000000
    assert batch["input_dry_g"] == 18000000
    assert charged_bale["status"] == "pulped"
    with pytest.raises(ConflictError):
        charge_pulper_batch(
            store,
            registry,
            code="PULP-2",
            facility_id=facility_id,
            bale_id=row_int(bale, "id"),
            charged_on="2026-02-02",
            operator="ruth",
        )


def test_void_batch_returns_bale(store: Store, registry: SpecRegistry) -> None:
    facility_id, grade_id = seed_base(store, registry)
    bale = seed_bale(store, registry, facility_id, grade_id)
    batch_id = charge(store, registry, facility_id, row_int(bale, "id"))
    result = void_pulper_batch(store, registry, batch_id)
    voided = cast(dict[str, object], result["batch"])
    returned = cast(dict[str, object], result["bale"])
    assert voided["status"] == "void"
    assert returned["status"] == "accepted"
    with pytest.raises(ConflictError):
        void_pulper_batch(store, registry, batch_id)


def test_run_repulp_creates_fibre_and_reject(store: Store, registry: SpecRegistry) -> None:
    facility_id, grade_id = seed_base(store, registry)
    bale = seed_bale(store, registry, facility_id, grade_id)
    batch_id = charge(store, registry, facility_id, row_int(bale, "id"))
    result = run_repulp(
        store,
        registry,
        code="RUN-1",
        facility_id=facility_id,
        pulper_batch_id=batch_id,
        run_on="2026-02-03",
        operator="ruth",
        fibre_lot_code="FIB-1",
        reject_code="REJ-1",
        destination="Energy Recovery",
        fibre_g=17000000,
        reject_g=2000000,
        loss_g=1000000,
        moisture_bp=1000,
        brightness_bp=4500,
        disposal_cents_per_tonne=8000,
    )
    run = cast(dict[str, object], result["run"])
    lot = cast(dict[str, object], result["fibre_lot"])
    reject = cast(dict[str, object], result["reject_load"])
    batch = cast(dict[str, object], result["batch"])
    assert result["yield_bp"] == 8500
    assert result["loss_bp"] == 1500
    assert run["yield_bp"] == 8500
    assert lot["status"] == "available"
    assert lot["stock_g"] == 17000000
    assert lot["dry_g"] == 15300000
    assert lot["grade_id"] == grade_id
    assert reject["status"] == "pending"
    assert reject["net_g"] == 2000000
    assert reject["disposal_cents"] == 16000
    assert batch["status"] == "completed"


def test_repulp_balance_mismatch_rolls_back(store: Store, registry: SpecRegistry) -> None:
    facility_id, grade_id = seed_base(store, registry)
    bale = seed_bale(store, registry, facility_id, grade_id)
    batch_id = charge(store, registry, facility_id, row_int(bale, "id"))
    with pytest.raises(ValidationError):
        run_repulp(
            store,
            registry,
            code="RUN-X",
            facility_id=facility_id,
            pulper_batch_id=batch_id,
            run_on="2026-02-03",
            operator="ruth",
            fibre_lot_code="FIB-X",
            reject_code="REJ-X",
            destination="Energy Recovery",
            fibre_g=17000000,
            reject_g=2000000,
            loss_g=999999,
        )
    assert list_records(store, registry, "repulp-run") == []
    assert list_records(store, registry, "fibre-lot") == []
    assert list_records(store, registry, "reject-load") == []
    batch = get_record(store, registry, "pulper-batch", batch_id)
    assert batch["status"] == "charged"


def test_repulp_completed_batch_refused(store: Store, registry: SpecRegistry) -> None:
    facility_id, grade_id = seed_base(store, registry)
    bale = seed_bale(store, registry, facility_id, grade_id)
    batch_id = charge(store, registry, facility_id, row_int(bale, "id"))
    run_repulp(
        store,
        registry,
        code="RUN-1",
        facility_id=facility_id,
        pulper_batch_id=batch_id,
        run_on="2026-02-03",
        operator="ruth",
        fibre_lot_code="FIB-1",
        reject_code="REJ-1",
        destination="Energy Recovery",
        fibre_g=17000000,
        reject_g=2000000,
        loss_g=1000000,
    )
    with pytest.raises(ConflictError):
        run_repulp(
            store,
            registry,
            code="RUN-2",
            facility_id=facility_id,
            pulper_batch_id=batch_id,
            run_on="2026-02-04",
            operator="ruth",
            fibre_lot_code="FIB-2",
            reject_code="REJ-2",
            destination="Energy Recovery",
            fibre_g=17000000,
            reject_g=2000000,
            loss_g=1000000,
        )
    assert len(list_records(store, registry, "repulp-run")) == 1
    with pytest.raises(ConflictError):
        void_pulper_batch(store, registry, batch_id)
