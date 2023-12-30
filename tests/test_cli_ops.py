"""Operational CLI commands end to end: commercial flow."""

import json
from pathlib import Path

import pytest

from sortmark.cli import main


def invoke(capsys: pytest.CaptureFixture[str], db: Path, *argv: str) -> dict[str, object]:
    assert main(["--db", str(db), *argv]) == 0
    result = json.loads(capsys.readouterr().out)
    assert isinstance(result, dict)
    return result


def seed_trade(capsys: pytest.CaptureFixture[str], db: Path) -> None:
    invoke(capsys, db, "init")
    invoke(capsys, db, "facility", "add", "--code", "MRF1", "--name", "North", "--city", "Leeds")
    invoke(
        capsys,
        db,
        "material",
        "add",
        "--code",
        "PET",
        "--name",
        "PET bales",
        "--category",
        "plastic",
        "--price-cents-per-tonne",
        "12000",
    )
    invoke(capsys, db, "party", "add", "--code", "BUYER1", "--name", "Repro", "--kind", "buyer")
    invoke(
        capsys,
        db,
        "shipment",
        "add",
        "--code",
        "SH1",
        "--facility-id",
        "1",
        "--party-id",
        "1",
        "--material-id",
        "1",
        "--total-kg",
        "10000",
        "--price-cents-per-tonne",
        "12000",
        "--shipped-on",
        "2026-12-10",
    )
    invoke(capsys, db, "shipment", "transition", "1", "confirmed")
    invoke(capsys, db, "shipment", "transition", "1", "dispatched")
    invoke(capsys, db, "shipment", "transition", "1", "delivered")


def test_commercial_ops_via_cli(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db = tmp_path / "plant.db"
    seed_trade(capsys, db)
    settlement = invoke(
        capsys,
        db,
        "build-settlement",
        "--code",
        "SET-DEC",
        "--party-id",
        "1",
        "--material-id",
        "1",
        "--period-start",
        "2026-12-01",
        "--period-end",
        "2026-12-31",
        "--base-cents-per-tonne",
        "12000",
    )
    assert settlement["total_kg"] == 10_000
    assert settlement["price_cents_per_tonne"] == 12_000
    assert settlement["gross_cents"] == 120_000
    assert settlement["rebate_rate_bp"] == 0
    assert settlement["net_cents"] == 120_000
    assert settlement["shipment_count"] == 1

    priced = invoke(capsys, db, "price-shipment", "1")
    assert priced["total_cents"] == 120_000
    invoice = invoke(
        capsys,
        db,
        "invoice-shipment",
        "--code",
        "INV1",
        "--shipment-id",
        "1",
        "--tax-bp",
        "2000",
        "--issued-on",
        "2026-12-15",
    )
    assert invoice["amount_cents"] == 120_000
    assert invoice["total_cents"] == 144_000
    invoke(capsys, db, "invoice", "transition", "1", "issued")

    allocation = invoke(
        capsys,
        db,
        "allocate-payment",
        "--code-prefix",
        "PAY-DEC",
        "--party-id",
        "1",
        "--amount-cents",
        "100000",
        "--received-on",
        "2026-12-20",
    )
    assert allocation["allocated_cents"] == 100_000
    assert allocation["unallocated_cents"] == 0
    allocations = allocation["allocations"]
    assert isinstance(allocations, list)
    assert [row["code"] for row in allocations] == ["PAY-DEC-1"]

    invoke(
        capsys,
        db,
        "credit-note",
        "add",
        "--code",
        "CN1",
        "--party-id",
        "1",
        "--amount-cents",
        "44000",
        "--issued-on",
        "2026-12-21",
    )
    invoke(capsys, db, "credit-note", "transition", "1", "issued")
    applied = invoke(capsys, db, "apply-credit-note", "--credit-note-id", "1", "--invoice-id", "1")
    assert applied["applied_now_cents"] == 44_000
    assert applied["invoice_outstanding_cents"] == 0
    assert applied["status"] == "applied"
    shown = invoke(capsys, db, "invoice", "show", "1")
    assert shown["status"] == "paid"


def test_plant_and_env_ops_via_cli(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db = tmp_path / "plant.db"
    seed_trade(capsys, db)
    invoke(
        capsys,
        db,
        "user",
        "add",
        "--code",
        "ADA",
        "--name",
        "Ada",
        "--email",
        "ada@example.com",
        "--facility-id",
        "1",
    )
    invoke(capsys, db, "user", "transition", "1", "active")
    shift = invoke(
        capsys,
        db,
        "schedule-shift",
        "--code",
        "S1",
        "--user-id",
        "1",
        "--facility-id",
        "1",
        "--shift-date",
        "2026-12-26",
        "--start-minute",
        "360",
        "--end-minute",
        "840",
        "--break-minutes",
        "30",
    )
    assert shift["status"] == "scheduled"
    assert shift["kind"] == "early"

    invoke(
        capsys,
        db,
        "vehicle",
        "add",
        "--code",
        "TRUCK1",
        "--kind",
        "artic",
        "--capacity-kg",
        "26000",
        "--tare-kg",
        "12000",
    )
    checked_in = invoke(
        capsys,
        db,
        "check-in-vehicle",
        "--vehicle-id",
        "1",
        "--facility-id",
        "1",
        "--gross-kg",
        "30000",
        "--at",
        "2026-12-26T06:05:00",
    )
    assert checked_in["status"] == "on_site"
    assert checked_in["last_payload_kg"] == 18_000
    checked_out = invoke(
        capsys,
        db,
        "check-out-vehicle",
        "--vehicle-id",
        "1",
        "--gross-kg",
        "12500",
        "--at",
        "2026-12-26T09:00:00",
    )
    assert checked_out["status"] == "off_site"
    assert checked_out["last_payload_kg"] == 500

    invoke(
        capsys,
        db,
        "gate-pass",
        "add",
        "--code",
        "GP1",
        "--facility-id",
        "1",
        "--holder-name",
        "Sam",
        "--purpose",
        "delivery",
        "--valid-from",
        "2026-12-26",
        "--valid-to",
        "2026-12-27",
    )
    issued = invoke(capsys, db, "issue-gate-pass", "--pass-id", "1", "--on", "2026-12-26")
    assert issued["status"] == "issued"
    revoked = invoke(capsys, db, "revoke-gate-pass", "--pass-id", "1")
    assert revoked["status"] == "revoked"

    invoke(
        capsys,
        db,
        "visitor",
        "add",
        "--code",
        "VIS1",
        "--facility-id",
        "1",
        "--host-user-id",
        "1",
        "--name",
        "Vic",
    )
    signed_in = invoke(
        capsys, db, "sign-in-visitor", "--visitor-id", "1", "--at", "2026-12-26T10:00:00"
    )
    assert signed_in["status"] == "signed_in"
    signed_out = invoke(
        capsys, db, "sign-out-visitor", "--visitor-id", "1", "--at", "2026-12-26T11:30:00"
    )
    assert signed_out["status"] == "signed_out"

    suspended = invoke(capsys, db, "suspend-user", "--user-id", "1")
    assert suspended["status"] == "suspended"
    deactivated = invoke(capsys, db, "deactivate-user", "--user-id", "1", "--on", "2026-12-27")
    assert deactivated["status"] == "deactivated"
