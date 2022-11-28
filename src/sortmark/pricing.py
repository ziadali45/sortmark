"""Index-linked pricing: movement, caps, floors and exact rounding.

Prices are integer cents per tonne and movements integer basis
points (10000 bp is 100%). Every division rounds half-up; for a
negative movement the magnitude rounds half-up too, so a fall of
exactly half a basis point is -1 bp, never 0. Contract adjustments
clamp the movement first (cap on rises, floor on falls) and only
then apply it, so a capped price is exact rather than an
approximation of an uncapped one.
"""

from __future__ import annotations

from dataclasses import dataclass

from sortmark.errors import ValidationError

BP_WHOLE = 10_000
KG_PER_TONNE = 1_000


def _div_half_up(numerator: int, denominator: int) -> int:
    """Integer division rounding half away from zero; denominator > 0."""
    if denominator <= 0:
        raise ValidationError("denominator must be positive")
    if numerator >= 0:
        return (numerator + denominator // 2) // denominator
    return -((-numerator + denominator // 2) // denominator)


def _require_non_negative(name: str, value: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValidationError(f"{name} must be a non-negative integer")
    return value


def index_movement_bp(old_cents_per_tonne: int, new_cents_per_tonne: int) -> int:
    """Signed movement from old to new index price, in basis points."""
    _require_non_negative("old_cents_per_tonne", old_cents_per_tonne)
    _require_non_negative("new_cents_per_tonne", new_cents_per_tonne)
    if old_cents_per_tonne == 0:
        raise ValidationError("old index price must be positive to measure movement")
    change = new_cents_per_tonne - old_cents_per_tonne
    return _div_half_up(change * BP_WHOLE, old_cents_per_tonne)


def clamp_movement_bp(
    movement_bp: int,
    *,
    cap_bp: int | None = None,
    floor_bp: int | None = None,
) -> int:
    """Clamp a movement: ``cap_bp`` caps rises, ``floor_bp`` falls.

    Both bounds are magnitudes: cap 500 means at most +5.00%, floor
    300 means at most -3.00%. A bound of None leaves that side open.
    """
    if cap_bp is not None:
        _require_non_negative("cap_bp", cap_bp)
        movement_bp = min(movement_bp, cap_bp)
    if floor_bp is not None:
        _require_non_negative("floor_bp", floor_bp)
        movement_bp = max(movement_bp, -floor_bp)
    return movement_bp


def apply_movement_bp(cents: int, movement_bp: int) -> int:
    """``cents`` moved by ``movement_bp``, half-up, never negative."""
    _require_non_negative("cents", cents)
    if movement_bp <= -BP_WHOLE:
        raise ValidationError("movement_bp must be greater than -10000")
    moved = _div_half_up(cents * (BP_WHOLE + movement_bp), BP_WHOLE)
    return max(moved, 0)


def adjusted_price_cents_per_tonne(
    base_cents_per_tonne: int,
    movement_bp: int,
    *,
    cap_bp: int | None = None,
    floor_bp: int | None = None,
    min_cents_per_tonne: int | None = None,
    max_cents_per_tonne: int | None = None,
) -> int:
    """Contract price after a capped/floored index movement.

    Movement bounds apply first; absolute price bounds apply last,
    so the result always lies inside any absolute band given.
    """
    _require_non_negative("base_cents_per_tonne", base_cents_per_tonne)
    if (
        min_cents_per_tonne is not None
        and max_cents_per_tonne is not None
        and min_cents_per_tonne > max_cents_per_tonne
    ):
        raise ValidationError("min price cannot exceed max price")
    clamped = clamp_movement_bp(movement_bp, cap_bp=cap_bp, floor_bp=floor_bp)
    price = apply_movement_bp(base_cents_per_tonne, clamped)
    if min_cents_per_tonne is not None:
        _require_non_negative("min_cents_per_tonne", min_cents_per_tonne)
        price = max(price, min_cents_per_tonne)
    if max_cents_per_tonne is not None:
        _require_non_negative("max_cents_per_tonne", max_cents_per_tonne)
        price = min(price, max_cents_per_tonne)
    return price


def price_for_kg(kg: int, cents_per_tonne: int) -> int:
    """Value of ``kg`` at a per-tonne price, integer cents half-up."""
    _require_non_negative("kg", kg)
    _require_non_negative("cents_per_tonne", cents_per_tonne)
    return _div_half_up(kg * cents_per_tonne, KG_PER_TONNE)


@dataclass(frozen=True)
class PriceAdjustment:
    """One contract price adjustment, with every step kept visible."""

    base_cents_per_tonne: int
    raw_movement_bp: int
    applied_movement_bp: int
    adjusted_cents_per_tonne: int

    @property
    def capped(self) -> bool:
        return self.applied_movement_bp != self.raw_movement_bp

    @property
    def change_cents_per_tonne(self) -> int:
        return self.adjusted_cents_per_tonne - self.base_cents_per_tonne
