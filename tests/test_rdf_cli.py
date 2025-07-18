"""RDF CLI: gated operations and the combined report."""

import json
from pathlib import Path

import pytest

from sortmark.cli import COMMAND_PERMISSIONS, main
from sortmark.cli_rdf import RDF_COMMAND_PERMISSIONS
from sortmark.domain_people import PERMISSIONS


def invoke(capsys: pytest.CaptureFixture[str], db: Path, *argv: str) -> dict[str, object]:
    assert main(["--db", str(db), *argv]) == 0
    result = json.loads(capsys.readouterr().out)
    assert isinstance(result, dict)
    return result


def test_rdf_command_permissions() -> None:
    assert len(RDF_COMMAND_PERMISSIONS) == 9
    assert RDF_COMMAND_PERMISSIONS["accept-rdf-feedstock"] == "rdf.write"
    assert RDF_COMMAND_PERMISSIONS["assess-rdf-target"] == "rdf.write"
    assert RDF_COMMAND_PERMISSIONS["rdf-report"] == "report.view"
    assert "rdf.write" in PERMISSIONS
    assert PERMISSIONS.count("rdf.write") == 1
    for name, permission in RDF_COMMAND_PERMISSIONS.items():
        assert COMMAND_PERMISSIONS[name] == permission


def seed_cli_plant(capsys: pytest.CaptureFixture[str], db: Path) -> None:
    init = invoke(capsys, db, "init")
    migrations = init["migrations"]
    assert isinstance(migrations, list)
    assert {102, 103, 104}.issubset(set(migrations))
    facility = invoke(
        capsys, db, "facility", "add", "--code", "MRF1", "--name", "North Plant", "--city", "Leeds"
    )
    assert facility["id"] == 1
    feedstock = invoke(
        capsys,
        db,
        "rdf-feedstock",
        "add",
        "--code",
        "FS-1",
        "--facility-id",
        "1",
        "--label",
        "Plastic rejects",
        "--category",
        "plastic_reject",
        "--received-on",
        "2026-03-02",
        "--gross-grams",
        "2000000",
        "--moisture-bp",
        "1000",
        "--chlorine-bp",
        "40",
        "--inert-bp",
        "500",
    )
    assert feedstock["id"] == 1
    assert feedstock["status"] == "received"
    batch = invoke(
        capsys,
        db,
        "rdf-batch",
        "add",
        "--code",
        "RB-1",
        "--facility-id",
        "1",
        "--rdf-feedstock-id",
        "1",
        "--label",
        "March shred",
        "--started-on",
        "2026-03-03",
        "--operator",
        "Jo",
        "--input-grams",
        "2000000",
    )
    assert batch["id"] == 1
    assert batch["status"] == "planned"


def test_rdf_cli_flow(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    db = tmp_path / "plant.db"
    seed_cli_plant(capsys, db)
    accepted = invoke(capsys, db, "accept-rdf-feedstock", "--feedstock-id", "1")
    assert accepted["verdict"] == "accept"
    assert accepted["expected_rdf_grams"] == 1_520_000
    assert accepted["total_cents"] == 72960
    completed = invoke(
        capsys,
        db,
        "complete-rdf-batch",
        "--batch-id",
        "1",
        "--rdf-grams",
        "1520000",
        "--aggregate-grams",
        "200000",
        "--fines-grams",
        "150000",
        "--reject-grams",
        "100000",
    )
    assert completed["yield_bp"] == 7600
    assert completed["loss_grams"] == 30_000
    bale = invoke(
        capsys,
        db,
        "book-rdf-bale",
        "--code",
        "BALE-1",
        "--facility-id",
        "1",
        "--label",
        "Kiln bale",
        "--grade",
        "standard",
        "--grams",
        "1000000",
        "--volume-litres",
        "1800",
        "--calorific-kj-per-kg",
        "19000",
        "--moisture-bp",
        "1000",
        "--chlorine-bp",
        "40",
        "--rdf-batch-id",
        "1",
    )
    assert bale["total_cents"] == 46740
    assert bale["calorific_band"] == "premium"
    aggregate = invoke(
        capsys,
        db,
        "book-aggregate-lot",
        "--code",
        "AGG-1",
        "--facility-id",
        "1",
        "--label",
        "Crushed concrete",
        "--aggregate-type",
        "crushed_concrete",
        "--grading",
        "fine",
        "--grams",
        "2000000",
        "--fines-bp",
        "400",
        "--contamination-bp",
        "100",
        "--rdf-batch-id",
        "1",
    )
    assert aggregate["total_cents"] == 19602
    assert aggregate["quality_grade"] == "construction"
