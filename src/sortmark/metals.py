"""Scrap metals operations: lots, separation, shearing, bales.

Checks and writes share one transaction so a lot cannot be
separated before it is accepted, a separation run cannot
recover more than went in, and a bale cannot be booked at a
density no buyer would take. Weights are integer kilograms,
shares integer basis points and money integer cents, priced
per kilogram with moisture and contamination deducted and
rounded half-up exactly once. Reports live in
:mod:`sortmark.metals_reports`.
"""

from __future__ import annotations

from sortmark.domain_metals import METAL_GRADES, METAL_TYPES
from sortmark.errors import ConflictError, ValidationError
from sortmark.metals_grading import bale_density_kg_per_m3 as bale_density_kg_per_m3
from sortmark.metals_grading import bale_density_verdict as bale_density_verdict
from sortmark.metals_grading import bale_expected_kg as bale_expected_kg
from sortmark.metals_grading import recovery_verdict as recovery_verdict
from sortmark.metals_grading import separation_loss_kg as separation_loss_kg
from sortmark.metals_grading import shear_scrap_bp as shear_scrap_bp
from sortmark.metals_grading import shear_yield_bp as shear_yield_bp
from sortmark.metals_grading import target_attainment_bp as target_attainment_bp
from sortmark.metals_grading import target_shortfall_kg as target_shortfall_kg
from sortmark.metals_grading import target_verdict as target_verdict
from sortmark.money import div_half_up, ratio_bp, require_non_negative, require_positive
from sortmark.records import create_record, get_record, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record, update_record
from sortmark.validation import require_choice, require_date
from sortmark.validation import require_percent_bp as _require_bp

CONTAMINATION_REJECT_BP = 800
CONTAMINATION_QUARANTINE_BP = 300
MOISTURE_QUARANTINE_BP = 1500
BASE_PRICE_CENTS_PER_KG = {
    "steel": 18,
    "cast_iron": 15,
    "aluminium": 145,
    "copper": 620,
    "brass": 380,
    "stainless": 110,
    "zinc": 160,
    "lead": 150,
    "mixed": 25,
}
GRADE_MULTIPLIER_BP = {
    "heavy_melt": 11000,
    "shredded": 10000,
    "busheling": 11500,
    "ubc": 9000,
    "extrusion": 12000,
    "wire": 12500,
    "mixed": 8000,
}


def ferrous_split_kg(kg: int, ferrous_bp: int) -> tuple[int, int]:
    """Ferrous and non-ferrous kilograms in a lot, half-up once.

    The ferrous share rounds half-up and the non-ferrous rest
    is what remains, so the two parts always sum to the lot.
    """
    require_non_negative("kg", kg)
    _require_bp("ferrous_bp", ferrous_bp)
    ferrous = div_half_up(kg * ferrous_bp, 10000)
    return ferrous, kg - ferrous


def deduction_bp(moisture_bp: int, contamination_bp: int) -> int:
    """Combined moisture and contamination deduction in bp."""
    _require_bp("moisture_bp", moisture_bp)
    _require_bp("contamination_bp", contamination_bp)
    total = moisture_bp + contamination_bp
    if total > 10000:
        raise ValidationError("moisture_bp and contamination_bp exceed the whole lot")
    return total


def payable_kg(kg: int, moisture_bp: int, contamination_bp: int) -> int:
    """Kilograms paid for after moisture/contamination deduction."""
    require_non_negative("kg", kg)
    kept_bp = 10000 - deduction_bp(moisture_bp, contamination_bp)
    return div_half_up(kg * kept_bp, 10000)


def lot_value_cents(
    kg: int, price_cents_per_kg: int, moisture_bp: int, contamination_bp: int
) -> int:
    """Lot value at a per-kilogram price, deduction applied once.

    The kept share and the price multiply the gross weight in
    one expression, so the cent total rounds half-up a single
    time rather than through a rounded payable weight.
    """
    require_non_negative("kg", kg)
    require_non_negative("price_cents_per_kg", price_cents_per_kg)
    kept_bp = 10000 - deduction_bp(moisture_bp, contamination_bp)
    return div_half_up(kg * price_cents_per_kg * kept_bp, 10000)


def grade_price_cents_per_kg(metal_type: str, grade: str) -> int:
    """Indicative grade price: base metal price times grade band."""
    require_choice("metal_type", metal_type, METAL_TYPES)
    require_choice("grade", grade, METAL_GRADES)
    base = BASE_PRICE_CENTS_PER_KG[metal_type]
    return div_half_up(base * GRADE_MULTIPLIER_BP[grade], 10000)


def metal_value_cents(
    kg: int,
    metal_type: str,
    grade: str,
    moisture_bp: int,
    contamination_bp: int,
) -> int:
    """Grade-priced metal value in cents, rounded half-up once.

    Base price, grade multiplier and kept share all enter one
    numerator; pricing through a rounded per-kilogram figure
    first would round twice and drift on heavy lots.
    """
    require_non_negative("kg", kg)
    require_choice("metal_type", metal_type, METAL_TYPES)
    require_choice("grade", grade, METAL_GRADES)
    kept_bp = 10000 - deduction_bp(moisture_bp, contamination_bp)
    base = BASE_PRICE_CENTS_PER_KG[metal_type]
    multiplier = GRADE_MULTIPLIER_BP[grade]
    return div_half_up(kg * base * multiplier * kept_bp, 100_000_000)


def lot_verdict(moisture_bp: int, contamination_bp: int) -> str:
    """Gate verdict for an incoming scrap lot.

    Dirt, plastic and rubber past eight percent is rejected
    outright; lesser contamination or a rain-soaked load is
    quarantined for picking and drying; the rest is accepted
    straight to the separation line.
    """
    _require_bp("moisture_bp", moisture_bp)
    _require_bp("contamination_bp", contamination_bp)
    if contamination_bp > CONTAMINATION_REJECT_BP:
        return "reject"
    if contamination_bp > CONTAMINATION_QUARANTINE_BP:
        return "quarantine"
    if moisture_bp > MOISTURE_QUARANTINE_BP:
        return "quarantine"
    return "accept"


def grade_eligible(
    moisture_bp: int,
    contamination_bp: int,
    max_moisture_bp: int,
    max_contamination_bp: int,
) -> bool:
    """True when a lot sits inside a grade's moisture/dirt caps."""
    _require_bp("moisture_bp", moisture_bp)
    _require_bp("contamination_bp", contamination_bp)
    _require_bp("max_moisture_bp", max_moisture_bp)
    _require_bp("max_contamination_bp", max_contamination_bp)
    return moisture_bp <= max_moisture_bp and contamination_bp <= max_contamination_bp


def blend_ferrous_bp(parts: tuple[tuple[int, int], ...]) -> int:
    """Ferrous share of a blend of (kg, ferrous_bp) parts, half-up."""
    if not parts:
        raise ValidationError("blend needs at least one part")
    total_kg = 0
    weighted = 0
    for kg, ferrous_bp in parts:
        require_non_negative("kg", kg)
        _require_bp("ferrous_bp", ferrous_bp)
        total_kg += kg
        weighted += kg * ferrous_bp
    require_positive("total_kg", total_kg)
    return div_half_up(weighted, total_kg)


def ferrous_share_bp(ferrous_kg: int, total_kg: int) -> int:
    """Ferrous share of a separated total in basis points."""
    require_non_negative("ferrous_kg", ferrous_kg)
    require_non_negative("total_kg", total_kg)
    return ratio_bp(ferrous_kg, total_kg)


def separation_recovery_bp(recovered_kg: int, available_kg: int) -> int:
    """Recovered share of the metal available to a separator."""
    require_non_negative("recovered_kg", recovered_kg)
    require_non_negative("available_kg", available_kg)
    return ratio_bp(recovered_kg, available_kg)


def accept_metal_lot(
    store: Store, registry: SpecRegistry, lot_id: int, *, actor: str = "cli"
) -> dict[str, object]:
    """Gate a received lot and price it in one transaction.

    The verdict comes from the lot's own moisture and
    contamination; the stored total prices the gross weight
    at the lot's cents-per-kilogram rate (or the base metal
    price when no rate was agreed) less the deduction.
    """
    with store.transaction():
        lot = get_record(store, registry, "metal-lot", lot_id)
        if str(lot["status"]) not in ("received", "quarantined"):
            raise ConflictError(f"metal lot {lot['code']} is {lot['status']}")
        moisture = row_int(lot, "moisture_bp")
        contamination = row_int(lot, "contamination_bp")
        verdict = lot_verdict(moisture, contamination)
        price = row_int(lot, "price_cents_per_kg")
        if price == 0:
            price = BASE_PRICE_CENTS_PER_KG[str(lot["metal_type"])]
        total = lot_value_cents(row_int(lot, "gross_kg"), price, moisture, contamination)
        update_record(
            store,
            registry,
            "metal-lot",
            lot_id,
            {"price_cents_per_kg": price, "total_cents": total},
            actor=actor,
        )
        target = {"accept": "accepted", "quarantine": "quarantined", "reject": "rejected"}[verdict]
        if target == str(lot["status"]):
            updated = get_record(store, registry, "metal-lot", lot_id)
        else:
            updated = transition_record(store, registry, "metal-lot", lot_id, target, actor=actor)
    ferrous, nonferrous = ferrous_split_kg(row_int(lot, "gross_kg"), row_int(lot, "ferrous_bp"))
    return {
        "lot": updated,
        "verdict": verdict,
        "payable_kg": payable_kg(row_int(lot, "gross_kg"), moisture, contamination),
        "ferrous_kg": ferrous,
        "nonferrous_kg": nonferrous,
        "total_cents": total,
    }


def record_magnet_run(
    store: Store,
    registry: SpecRegistry,
    lot_id: int,
    *,
    code: str,
    run_on: str,
    operator: str,
    input_kg: int,
    ferrous_kg: int,
    nonferrous_kg: int,
    reject_kg: int = 0,
    magnet_strength_mt: int = 0,
    actor: str = "cli",
) -> dict[str, object]:
    """Run an accepted lot over the magnet, marking it separated."""
    require_date("run_on", run_on)
    require_positive("input_kg", input_kg)
    loss = separation_loss_kg(input_kg, ferrous_kg, nonferrous_kg, reject_kg)
    with store.transaction():
        lot = get_record(store, registry, "metal-lot", lot_id)
        if str(lot["status"]) != "accepted":
            raise ConflictError(f"metal lot {lot['code']} is {lot['status']}")
        if input_kg > row_int(lot, "gross_kg"):
            raise ValidationError("input_kg exceeds the lot gross_kg")
        run = create_record(
            store,
            registry,
            "magnet-separation-run",
            {
                "code": code,
                "metal_lot_id": lot_id,
                "run_on": run_on,
                "operator": operator,
                "input_kg": input_kg,
                "ferrous_kg": ferrous_kg,
                "nonferrous_kg": nonferrous_kg,
                "reject_kg": reject_kg,
                "magnet_strength_mt": magnet_strength_mt,
            },
            actor=actor,
        )
        updated = transition_record(store, registry, "metal-lot", lot_id, "separated", actor=actor)
    expected_ferrous, _ = ferrous_split_kg(input_kg, row_int(lot, "ferrous_bp"))
    recovery = separation_recovery_bp(ferrous_kg, expected_ferrous)
    return {
        "run": run,
        "lot": updated,
        "expected_ferrous_kg": expected_ferrous,
        "recovery_bp": recovery,
        "recovery_verdict": recovery_verdict(recovery),
        "ferrous_share_bp": ferrous_share_bp(ferrous_kg, ferrous_kg + nonferrous_kg),
        "loss_kg": loss,
    }


def record_eddy_run(
    store: Store,
    registry: SpecRegistry,
    lot_id: int,
    *,
    code: str,
    run_on: str,
    operator: str,
    input_kg: int,
    recovered_kg: int,
    residue_kg: int,
    reject_kg: int = 0,
    rotor_hz: int = 0,
    actor: str = "cli",
) -> dict[str, object]:
    """Run the non-ferrous fraction over the eddy separator.

    The lot must already be separated (or accepted, for a
    purely non-ferrous lot); the run marks it processed in
    the same transaction that records the recovery.
    """
    require_date("run_on", run_on)
    require_positive("input_kg", input_kg)
    loss = separation_loss_kg(input_kg, recovered_kg, residue_kg, reject_kg)
    with store.transaction():
        lot = get_record(store, registry, "metal-lot", lot_id)
        if str(lot["status"]) not in ("accepted", "separated"):
            raise ConflictError(f"metal lot {lot['code']} is {lot['status']}")
        if input_kg > row_int(lot, "gross_kg"):
            raise ValidationError("input_kg exceeds the lot gross_kg")
        run = create_record(
            store,
            registry,
            "eddy-current-run",
            {
                "code": code,
                "metal_lot_id": lot_id,
                "run_on": run_on,
                "operator": operator,
                "input_kg": input_kg,
                "recovered_kg": recovered_kg,
                "residue_kg": residue_kg,
                "reject_kg": reject_kg,
                "rotor_hz": rotor_hz,
            },
            actor=actor,
        )
        updated = transition_record(store, registry, "metal-lot", lot_id, "processed", actor=actor)
    recovery = separation_recovery_bp(recovered_kg, input_kg)
    return {
        "run": run,
        "lot": updated,
        "recovery_bp": recovery,
        "recovery_verdict": recovery_verdict(recovery),
        "residue_bp": ratio_bp(residue_kg, input_kg),
        "loss_kg": loss,
    }
