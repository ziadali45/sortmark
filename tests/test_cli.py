import json
from pathlib import Path

import pytest

from sortmark.cli import main


def invoke(capsys: pytest.CaptureFixture[str], db: Path, *argv: str) -> object:
    assert main(["--db", str(db), *argv]) == 0
    return json.loads(capsys.readouterr().out)


def test_cli_end_to_end(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db = tmp_path / "plant.db"
    init = invoke(capsys, db, "init")
    assert init == {"migrations": [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 18, 19, 20]}
    facility = invoke(
        capsys,
        db,
        "facility",
        "add",
        "--code",
        "MRF1",
        "--name",
        "North Plant",
        "--city",
        "Leeds",
    )
    assert isinstance(facility, dict)
    assert facility["code"] == "MRF1"
    material = invoke(
        capsys,
        db,
        "material",
        "add",
        "--code",
        "PET",
        "--name",
        "PET bottles",
        "--category",
        "plastic",
    )
    assert isinstance(material, dict)
    party = invoke(
        capsys,
        db,
        "party",
        "add",
        "--code",
        "CITY",
        "--name",
        "City Council",
        "--kind",
        "council",
    )
    assert isinstance(party, dict)
    load = invoke(
        capsys,
        db,
        "receive-load",
        "--code",
        "LOAD1",
        "--facility-id",
        "1",
        "--party-id",
        "1",
        "--material-id",
        "1",
        "--gross-kg",
        "26000",
        "--tare-kg",
        "14000",
        "--contamination-bp",
        "800",
        "--arrived-on",
        "2026-12-25",
    )
    assert isinstance(load, dict)
    assert load["net_kg"] == 12000
    assert load["status"] == "accepted"
    health = invoke(capsys, db, "health")
    assert isinstance(health, dict)
    assert health["status"] == "ok"
    balance = invoke(capsys, db, "mass-balance")
    assert isinstance(balance, dict)
    assert balance["inbound"] == [{"material_id": 1, "kg": 12000, "loads": 1}]


def test_cli_error_exit_code(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db = tmp_path / "plant.db"
    assert main(["--db", str(db), "facility", "show", "99"]) == 1
    assert "not_found" in capsys.readouterr().err
