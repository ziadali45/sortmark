"""Operational CLI commands end to end: residue and environment."""

from pathlib import Path

import pytest

from test_cli_ops import invoke, seed_trade


def test_residue_and_env_ops_via_cli(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db = tmp_path / "plant.db"
    seed_trade(capsys, db)
    invoke(
        capsys,
        db,
        "disposal-site",
        "add",
        "--code",
        "SITE1",
        "--name",
        "Landfill",
        "--kind",
        "landfill",
        "--party-id",
        "1",
        "--rate-cents-per-tonne",
        "5000",
        "--gate-fee-cents",
        "1000",
        "--tax-bp",
        "2000",
    )
    planned = invoke(
        capsys,
        db,
        "plan-residue",
        "--code",
        "RES1",
        "--facility-id",
        "1",
        "--disposal-site-id",
        "1",
        "--gross-kg",
        "20000",
        "--tare-kg",
        "8000",
        "--dispatched-on",
        "2026-12-26",
    )
    assert planned["net_kg"] == 12_000
    assert planned["cost_cents"] == 73_200
    assert planned["status"] == "planned"
    dispatched = invoke(capsys, db, "dispatch-residue", "--load-id", "1")
    assert dispatched["status"] == "dispatched"
    accepted = invoke(capsys, db, "accept-residue", "--load-id", "1", "--accepted-on", "2026-12-27")
    assert accepted["status"] == "accepted"
    assert accepted["accepted_on"] == "2026-12-27"

    emission = invoke(
        capsys,
        db,
        "record-emission",
        "--code",
        "EM1",
        "--facility-id",
        "1",
        "--parameter",
        "dust",
        "--value-milli",
        "900",
        "--limit-milli",
        "1000",
        "--measured-on",
        "2026-12-26",
    )
    assert emission["classification"] == "warning"

    effluent = invoke(
        capsys,
        db,
        "record-effluent",
        "--code",
        "EF1",
        "--facility-id",
        "1",
        "--parameter",
        "cod",
        "--value-milli",
        "2000",
        "--limit-milli",
        "1000",
        "--sampled-on",
        "2026-12-26",
    )
    assert effluent["classification"] == "noncompliant"
    sample = effluent["sample"]
    assert isinstance(sample, dict)
    assert sample["status"] == "noncompliant"
    assert sample["retest_due_on"] == "2027-01-02"
    retest = invoke(capsys, db, "schedule-retest", "--sample-id", "1")
    assert retest["status"] == "retest_pending"
    overdue = invoke(capsys, db, "overdue-retests", "--on", "2027-01-03")
    samples = overdue["samples"]
    assert isinstance(samples, list)
    assert [row["code"] for row in samples] == ["EF1"]
