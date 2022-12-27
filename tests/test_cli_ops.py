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
        "--status",
        "delivered",
    )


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
        "--status",
        "issued",
    )
    applied = invoke(capsys, db, "apply-credit-note", "--credit-note-id", "1", "--invoice-id", "1")
    assert applied["applied_now_cents"] == 44_000
    assert applied["invoice_outstanding_cents"] == 0
    assert applied["status"] == "applied"
    shown = invoke(capsys, db, "invoice", "show", "1")
    assert shown["status"] == "paid"
