from collections.abc import Iterator
from pathlib import Path

import pytest

from sortmark.app import all_migrations, build_registry
from sortmark.domain_planning import register_planning
from sortmark.errors import ValidationError
from sortmark.planning import (
    effective_capacity_kg,
    headroom_kg,
    utilisation_bp,
    variance_bp,
    variance_kg,
)
from sortmark.schema_planning import PLANNING_MIGRATIONS
from sortmark.specs import SpecRegistry
from sortmark.store import Store


@pytest.fixture()
def registry() -> SpecRegistry:
    built = build_registry()
    if "production-plan" not in built.names():
        register_planning(built)
    return built


@pytest.fixture()
def store(tmp_path: Path) -> Iterator[Store]:
    opened = Store(tmp_path / "planning.db")
    opened.migrate(all_migrations())
    if 42 not in opened.applied_migrations():
        opened.migrate(PLANNING_MIGRATIONS)
    yield opened
    opened.close()


def test_variance_exact_values() -> None:
    assert variance_kg(80000, 72000) == -8000
    assert variance_kg(80000, 88000) == 8000
    assert variance_bp(80000, 72000) == -1000
    assert variance_bp(80000, 88000) == 1000
    assert variance_bp(80000, 80000) == 0
    # -1/3 in bp is -3333.33..., half away from zero to -3333.
    assert variance_bp(30000, 20000) == -3333
    # 1/16000 = 0.625 bp, half-up to 1; -0.625 bp to -1.
    assert variance_bp(16000, 16001) == 1
    assert variance_bp(16000, 15999) == -1
    assert variance_bp(0, 0) == 0
    assert variance_bp(0, 5000) == 10000
    with pytest.raises(ValidationError):
        variance_bp(-1, 0)
    with pytest.raises(ValidationError):
        variance_kg(0, -1)


def test_utilisation_and_effective_capacity_exact() -> None:
    # 240 of 2400 minutes down: 100000 * 2160/2400 = 90000 exactly.
    assert effective_capacity_kg(100000, 2400, 240) == 90000
    assert effective_capacity_kg(100000, 2400, 0) == 100000
    assert effective_capacity_kg(100000, 2400, 2400) == 0
    assert effective_capacity_kg(0, 0, 0) == 0
    # 100001 * 2/3 = 66667.33..., half-up to 66667.
    assert effective_capacity_kg(100001, 3, 1) == 66667
    with pytest.raises(ValidationError, match="exceeds"):
        effective_capacity_kg(100000, 2400, 2401)
    assert utilisation_bp(80000, 90000) == 8888
    assert utilisation_bp(90000, 90000) == 10000
    assert utilisation_bp(99000, 90000) == 11000
    assert utilisation_bp(80000, 0) == 0
    assert headroom_kg(90000, 80000) == 10000
    assert headroom_kg(90000, 99000) == -9000
