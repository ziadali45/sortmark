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
