"""requirements.txt must mirror pyproject runtime dependencies."""

from __future__ import annotations

from pathlib import Path

import tomllib

ROOT = Path(__file__).resolve().parent.parent


def test_requirements_mirror_pyproject_dependencies() -> None:
    pyproject = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    declared = pyproject["project"]["dependencies"]
    lines = [
        line.strip()
        for line in (ROOT / "requirements.txt").read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.strip().startswith("#")
    ]
    assert lines == declared
    assert lines == [
        "structlog==22.1.0",
        "prometheus-client==0.14.1",
        "jsonschema==4.16.0",
        "sentry-sdk==3.1.0",
    ]
