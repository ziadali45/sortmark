"""Metals audit trail, permission and transaction rollback."""

import pytest

from sortmark.audit import audit_counts, audit_trail
from sortmark.domain_people import PERMISSIONS
from sortmark.errors import ConflictError, ValidationError
from sortmark.metals import accept_metal_lot, record_magnet_run
from sortmark.metals_trading import bale_metal
from sortmark.records import create_record, get_record, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from test_metals_ops import seed_facility, seed_grade, seed_lot


def test_metals_write_permission_is_registered() -> None:
    assert "metals.write" in PERMISSIONS
    assert PERMISSIONS.count("metals.write") == 1


def test_accept_and_magnet_write_audit_rows(store: Store, registry: SpecRegistry) -> None:
    facility_id = seed_facility(store, registry)
    lot_id = row_int(seed_lot(store, registry, facility_id), "id")
    accept_metal_lot(store, registry, lot_id, actor="ruth")
    record_magnet_run(
        store,
        registry,
        lot_id,
        code="MAG-1",
        run_on="2026-03-03",
        operator="Jo",
        input_kg=10000,
        ferrous_kg=5700,
        nonferrous_kg=3800,
        reject_kg=300,
        actor="ruth",
    )
    trail = audit_trail(store, entity="metal-lot")
    assert [(row["action"], row["actor"]) for row in trail] == [
        ("transition", "ruth"),
        ("transition", "ruth"),
        ("update", "ruth"),
        ("create", "cli"),
    ]
    assert trail[0]["detail"] == {"from": "accepted", "to": "separated"}
    assert trail[1]["detail"] == {"from": "received", "to": "accepted"}
    run_trail = audit_trail(store, entity="magnet-separation-run")
    assert [(row["action"], row["actor"]) for row in run_trail] == [("create", "ruth")]
    counts = {
        (str(row["entity"]), str(row["action"])): row["events"] for row in audit_counts(store)
    }
    assert counts[("metal-lot", "transition")] == 2
    assert counts[("metal-lot", "update")] == 1
    assert counts[("magnet-separation-run", "create")] == 1


def test_failed_magnet_run_leaves_lot_accepted(store: Store, registry: SpecRegistry) -> None:
    facility_id = seed_facility(store, registry)
    lot_id = row_int(seed_lot(store, registry, facility_id), "id")
    accept_metal_lot(store, registry, lot_id)
    with pytest.raises(ValidationError):
        record_magnet_run(
            store,
            registry,
            lot_id,
            code="MAG-X",
            run_on="2026-03-03",
            operator="Jo",
            input_kg=10000,
            ferrous_kg=7000,
            nonferrous_kg=4000,
        )
    assert get_record(store, registry, "metal-lot", lot_id)["status"] == "accepted"
    assert audit_trail(store, entity="magnet-separation-run") == []


def test_draft_grade_bale_writes_no_bale(store: Store, registry: SpecRegistry) -> None:
    facility_id = seed_facility(store, registry)
    grade = seed_grade(store, registry, facility_id)
    with pytest.raises(ConflictError):
        bale_metal(
            store,
            registry,
            code="MB-DRAFT",
            facility_id=facility_id,
            label="Draft grade bale",
            metal_type="copper",
            baled_on="2026-03-05",
            kg=800,
            length_mm=1200,
            width_mm=800,
            height_mm=800,
            metal_grade_id=row_int(grade, "id"),
        )
    assert audit_trail(store, entity="metal-bale") == []
    rows = store.query("SELECT COUNT(*) AS bales FROM metal_bales")
    assert row_int(rows[0], "bales") == 0
    source = create_record(
        store,
        registry,
        "metal-source",
        {"code": "SRC-AUDIT", "facility_id": facility_id, "label": "Audit source"},
    )
    assert source["status"] == "active"
