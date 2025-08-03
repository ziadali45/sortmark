"""Digestate and biogas rules: tank, gas quality, nutrients.

No store access lives here; every function takes plain
integers (litres, basis points, cubic metres) and either
returns an exact integer or verdict, or raises
:class:`sortmark.errors.ValidationError`. Windrow rules
live in :mod:`sortmark.organics_rules`, which re-exports
these names.
"""

from __future__ import annotations

from sortmark.errors import ValidationError
from sortmark.money import div_half_up, ratio_bp, require_non_negative, require_positive
from sortmark.validation import require_percent_bp as _require_bp


def digestate_fill_bp(capacity_litres: int, current_litres: int) -> int:
    """Digestate tank fill share in basis points, floored."""
    require_positive("capacity_litres", capacity_litres)
    require_non_negative("current_litres", current_litres)
    if current_litres > capacity_litres:
        raise ValidationError("current_litres cannot exceed capacity_litres")
    return ratio_bp(current_litres, capacity_litres)


def digestate_standing(capacity_litres: int, current_litres: int) -> str:
    """Digestate standing: empty, low, ok or full."""
    fill = digestate_fill_bp(capacity_litres, current_litres)
    if current_litres == 0:
        return "empty"
    if fill <= 1000:
        return "low"
    if fill >= 9500:
        return "full"
    return "ok"


def digestate_headroom_litres(capacity_litres: int, current_litres: int) -> int:
    """Litres a digestate tank can still take."""
    digestate_fill_bp(capacity_litres, current_litres)
    return capacity_litres - current_litres


def _litres_share_kg(current_litres: int, share_bp: int, name: str) -> int:
    """Mass of one share of digestate, one litre weighing one kg."""
    require_non_negative("current_litres", current_litres)
    _require_bp(name, share_bp)
    return div_half_up(current_litres * share_bp, 10000)


def digestate_solids_kg(current_litres: int, solids_bp: int) -> int:
    """Dry solids held in digestate, one litre weighing one kg."""
    return _litres_share_kg(current_litres, solids_bp, "solids_bp")


def days_to_full(capacity_litres: int, current_litres: int, daily_inflow_litres: int) -> int:
    """Whole days until a digestate tank fills, floored."""
    require_positive("daily_inflow_litres", daily_inflow_litres)
    return digestate_headroom_litres(capacity_litres, current_litres) // daily_inflow_litres


def methane_m3(flow_m3: int, methane_bp: int) -> int:
    """Methane volume in a biogas flow, rounded half up."""
    require_non_negative("flow_m3", flow_m3)
    _require_bp("methane_bp", methane_bp)
    return div_half_up(flow_m3 * methane_bp, 10000)


def biogas_energy_kwh(flow_m3: int, methane_bp: int) -> int:
    """Gross energy in a biogas flow at ten kWh per methane m3."""
    return methane_m3(flow_m3, methane_bp) * 10


def biogas_verdict(methane_bp: int, co2_bp: int) -> str:
    """Biogas quality standing from its methane share.

    Past 55 percent methane the gas runs the engine well;
    under 35 percent it will not sustain combustion and goes
    to flare until the digester recovers.
    """
    _require_bp("methane_bp", methane_bp)
    _require_bp("co2_bp", co2_bp)
    if methane_bp + co2_bp > 10000:
        raise ValidationError("methane_bp and co2_bp cannot exceed 10000 together")
    if methane_bp >= 5500:
        return "good"
    if methane_bp >= 4500:
        return "fair"
    if methane_bp >= 3500:
        return "poor"
    return "flare_only"


def flare_required(methane_bp: int, pressure_mbar: int) -> bool:
    """True when gas must flare: too weak to burn or over pressure."""
    _require_bp("methane_bp", methane_bp)
    require_non_negative("pressure_mbar", pressure_mbar)
    return methane_bp < 3500 or pressure_mbar > 30


def nutrient_kg(current_litres: int, nutrient_bp: int) -> int:
    """Nutrient mass in digestate at a stated share, half up."""
    return _litres_share_kg(current_litres, nutrient_bp, "nutrient_bp")
