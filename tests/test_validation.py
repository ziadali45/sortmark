import pytest

from sortmark.errors import ValidationError
from sortmark.validation import (
    require_cents,
    require_code,
    require_date,
    require_int,
    require_month,
    require_percent_bp,
    require_slug,
    require_text,
)


def test_require_text_strips() -> None:
    assert require_text("name", "  North Plant ") == "North Plant"


def test_require_text_rejects_blank() -> None:
    with pytest.raises(ValidationError, match="name"):
        require_text("name", "   ")


def test_require_code_uppercases() -> None:
    assert require_code("code", "pet-1") == "PET-1"


def test_require_code_rejects_spaces() -> None:
    with pytest.raises(ValidationError):
        require_code("code", "PET 1")


def test_require_slug_lowercases() -> None:
    assert require_slug("slug", "Line-A") == "line-a"


def test_require_int_rejects_bool() -> None:
    with pytest.raises(ValidationError):
        require_int("kg", True)


def test_require_int_bounds() -> None:
    assert require_int("kg", 5, minimum=0, maximum=10) == 5
    with pytest.raises(ValidationError, match="at least 0"):
        require_int("kg", -1, minimum=0)


def test_require_percent_bp_bounds() -> None:
    assert require_percent_bp("rate", 10_000) == 10_000
    with pytest.raises(ValidationError):
        require_percent_bp("rate", 10_001)


def test_require_cents_rejects_negative() -> None:
    with pytest.raises(ValidationError):
        require_cents("price", -1)


def test_require_date_round_trip() -> None:
    assert require_date("on", "2026-12-25") == "2026-12-25"
    with pytest.raises(ValidationError):
        require_date("on", "25/12/2026")


def test_require_month_optional_and_strict() -> None:
    require_month(None)
    require_month("2026-12")
    for bad in ("2026-13", "2026-00", "26-12", "2026/12", "2026-1"):
        with pytest.raises(ValidationError, match="YYYY-MM"):
            require_month(bad)
