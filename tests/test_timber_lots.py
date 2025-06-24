"""Timber lot receiving and contamination check operations."""

from typing import cast

import pytest

from sortmark.errors import ConflictError, ValidationError
from sortmark.records import create_record, get_record, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.timber_ops import receive_timber_lot, record_contamination_check
from sortmark.transitions import transition_record
from timber_seed import seed_base, seed_lot


def test_receive_accepted_lot_exact_weights(store: Store, registry: SpecRegistry) -> None:
    facility_id, source_id = seed_base(store, registry)
    result = receive_timber_lot(
        store,
        registry,
        code="LOT-1",
        facility_id=facility_id,
        source_id=source_id,
        supplier="City Demolition",
        received_on="2026-02-01",
        gross_g=20500000,
        tare_g=500000,
        moisture_bp=2000,
        contamination_bp=100,
    )
    lot = cast(dict[str, object], result["lot"])
    assert result["verdict"] == "accepted"
    assert result["grade_band"] == "clean"
    assert result["purchase_cents"] == 180000
    assert lot["status"] == "accepted"
    assert lot["net_g"] == 20000000
    assert lot["dry_g"] == 16000000


def test_receive_marginal_and_painted_lots(store: Store, registry: SpecRegistry) -> None:
    facility_id, source_id = seed_base(store, registry)
    marginal = receive_timber_lot(
        store,
        registry,
        code="LOT-M",
        facility_id=facility_id,
        source_id=source_id,
        supplier="City Demolition",
        received_on="2026-02-01",
        gross_g=10000000,
        moisture_bp=3000,
        contamination_bp=100,
    )
    assert marginal["verdict"] == "marginal"
    assert cast(dict[str, object], marginal["lot"])["status"] == "accepted"
    assert marginal["purchase_cents"] == 78750
    painted = receive_timber_lot(
        store,
        registry,
        code="LOT-P",
        facility_id=facility_id,
        source_id=source_id,
        supplier="City Demolition",
        received_on="2026-02-01",
        gross_g=10000000,
        moisture_bp=2000,
        paint_bp=500,
    )
    assert painted["grade_band"] == "painted"
    assert painted["verdict"] == "accepted"


def test_receive_rejected_lots_recorded(store: Store, registry: SpecRegistry) -> None:
    facility_id, source_id = seed_base(store, registry)
    wet = receive_timber_lot(
        store,
        registry,
        code="LOT-W",
        facility_id=facility_id,
        source_id=source_id,
        supplier="City Demolition",
        received_on="2026-02-01",
        gross_g=10000000,
        moisture_bp=3600,
    )
    assert wet["verdict"] == "rejected"
    assert cast(dict[str, object], wet["lot"])["status"] == "rejected"
    treated = receive_timber_lot(
        store,
        registry,
        code="LOT-T",
        facility_id=facility_id,
        source_id=source_id,
        supplier="City Demolition",
        received_on="2026-02-01",
        gross_g=10000000,
        moisture_bp=2000,
        treatment_bp=500,
    )
    assert treated["grade_band"] == "treated"
    assert treated["verdict"] == "rejected"
    dirty = receive_timber_lot(
        store,
        registry,
        code="LOT-D",
        facility_id=facility_id,
        source_id=source_id,
        supplier="City Demolition",
        received_on="2026-02-01",
        gross_g=10000000,
        moisture_bp=2000,
        contamination_bp=501,
    )
    assert dirty["verdict"] == "rejected"


def test_receive_paused_source_and_wrong_facility_refused(
    store: Store, registry: SpecRegistry
) -> None:
    facility_id, source_id = seed_base(store, registry)
    other = create_record(
        store, registry, "facility", {"code": "MRF2", "name": "South", "city": "York"}
    )
    with pytest.raises(ConflictError):
        receive_timber_lot(
            store,
            registry,
            code="LOT-X",
            facility_id=row_int(other, "id"),
            source_id=source_id,
            supplier="City Demolition",
            received_on="2026-02-01",
            gross_g=10000000,
        )
    transition_record(store, registry, "timber-source", source_id, "paused")
    with pytest.raises(ConflictError):
        receive_timber_lot(
            store,
            registry,
            code="LOT-Y",
            facility_id=facility_id,
            source_id=source_id,
            supplier="City Demolition",
            received_on="2026-02-01",
            gross_g=10000000,
        )
    with pytest.raises(ValidationError):
        receive_timber_lot(
            store,
            registry,
            code="LOT-Z",
            facility_id=facility_id,
            source_id=source_id,
            supplier="City Demolition",
            received_on="2026-02-30",
            gross_g=10000000,
        )


def test_contamination_check_restates_lot(store: Store, registry: SpecRegistry) -> None:
    facility_id, source_id = seed_base(store, registry)
    lot = seed_lot(store, registry, facility_id, source_id)
    result = record_contamination_check(
        store,
        registry,
        code="CHK-1",
        facility_id=facility_id,
        checked_on="2026-02-02",
        tester="amy",
        sample_wet_g=1000,
        sample_dry_g=750,
        contaminant_g=30,
        lot_id=row_int(lot, "id"),
    )
    assert result["moisture_bp"] == 2500
    assert result["contamination_bp"] == 300
    assert result["lot_status"] == "accepted"
    updated = get_record(store, registry, "timber-lot", row_int(lot, "id"))
    assert updated["moisture_bp"] == 2500
    assert updated["contamination_bp"] == 300
    assert updated["dry_g"] == 15000000


def test_contamination_check_rejects_over_limit_lot(store: Store, registry: SpecRegistry) -> None:
    facility_id, source_id = seed_base(store, registry)
    lot = seed_lot(store, registry, facility_id, source_id)
    result = record_contamination_check(
        store,
        registry,
        code="CHK-1",
        facility_id=facility_id,
        checked_on="2026-02-02",
        tester="amy",
        sample_wet_g=1000,
        sample_dry_g=800,
        contaminant_g=60,
        lot_id=row_int(lot, "id"),
    )
    assert result["contamination_bp"] == 600
    assert result["lot_status"] == "rejected"
    wet_lot = seed_lot(store, registry, facility_id, source_id, code="LOT-2")
    wet = record_contamination_check(
        store,
        registry,
        code="CHK-2",
        facility_id=facility_id,
        checked_on="2026-02-02",
        tester="amy",
        sample_wet_g=1000,
        sample_dry_g=600,
        lot_id=row_int(wet_lot, "id"),
    )
    assert wet["moisture_bp"] == 4000
    assert wet["lot_status"] == "rejected"


def test_contamination_check_guards(store: Store, registry: SpecRegistry) -> None:
    facility_id, source_id = seed_base(store, registry)
    lot = seed_lot(store, registry, facility_id, source_id)
    with pytest.raises(ValidationError):
        record_contamination_check(
            store,
            registry,
            code="CHK-X",
            facility_id=facility_id,
            checked_on="2026-02-02",
            tester="amy",
            sample_wet_g=1000,
            sample_dry_g=800,
        )
    other = create_record(
        store, registry, "facility", {"code": "MRF2", "name": "South", "city": "York"}
    )
    with pytest.raises(ConflictError):
        record_contamination_check(
            store,
            registry,
            code="CHK-Y",
            facility_id=row_int(other, "id"),
            checked_on="2026-02-02",
            tester="amy",
            sample_wet_g=1000,
            sample_dry_g=800,
            lot_id=row_int(lot, "id"),
        )
    with pytest.raises(ValidationError):
        record_contamination_check(
            store,
            registry,
            code="CHK-Z",
            facility_id=facility_id,
            checked_on="2026-02-02",
            tester="amy",
            sample_wet_g=1000,
            sample_dry_g=800,
            contaminant_g=1001,
            lot_id=row_int(lot, "id"),
        )
