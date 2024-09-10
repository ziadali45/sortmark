"""Residual audit trail and permission registration."""

import pytest

from sortmark.audit import audit_counts, audit_trail
from sortmark.domain_people import PERMISSIONS
from sortmark.errors import ConflictError
from sortmark.records import row_int
from sortmark.residual import accept_disposal_load, dispatch_disposal_load
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from test_residual_specs import seed_base


def test_residual_write_permission_is_registered() -> None:
    assert "residual.write" in PERMISSIONS
    assert PERMISSIONS.count("residual.write") == 1


def test_dispatch_and_accept_write_audit_rows(store: Store, registry: SpecRegistry) -> None:
    base = seed_base(store, registry)
    load = dispatch_disposal_load(
        store,
        registry,
        code="LOAD-1",
        facility_id=base[0],
        stream_id=base[1],
        contractor_id=base[2],
        dispatched_on="2026-02-03",
        net_kg=12500,
        contamination_bp=1600,
        cell_id=base[3],
        actor="ruth",
    )["load"]
    assert isinstance(load, dict)
    accept_disposal_load(store, registry, row_int(load, "id"), actor="ruth")
    trail = audit_trail(store, entity="disposal-load")
    assert [(row["action"], row["actor"]) for row in trail] == [
        ("transition", "ruth"),
        ("create", "ruth"),
    ]
    detail = trail[0]["detail"]
    assert detail == {"from": "dispatched", "to": "accepted"}
    cell_trail = audit_trail(store, entity="landfill-cell")
    assert [row["action"] for row in cell_trail] == [
        "transition",
        "update",
        "create",
    ]
    counts = {
        (str(row["entity"]), str(row["action"])): row["events"] for row in audit_counts(store)
    }
    assert counts[("disposal-load", "create")] == 1
    assert counts[("disposal-load", "transition")] == 1
    assert counts[("landfill-cell", "update")] == 1
    assert counts[("landfill-cell", "transition")] == 1


def test_failed_dispatch_writes_no_audit_row(store: Store, registry: SpecRegistry) -> None:
    base = seed_base(store, registry)
    with pytest.raises(ConflictError):
        dispatch_disposal_load(
            store,
            registry,
            code="LOAD-9",
            facility_id=base[0],
            stream_id=base[1],
            contractor_id=base[2],
            dispatched_on="2026-02-03",
            net_kg=100001,
            cell_id=base[3],
        )
    assert audit_trail(store, entity="disposal-load") == []
