"""Textile recovery rules: composition, grading, pricing, targets.

Checks and writes share one transaction so a lot cannot be
sorted twice, a bale cannot be pressed from a retired grade,
and a rag order cannot complete past its input. Weights are
integer kilograms, money integer cents and shares integer
basis points; every division rounds half up exactly once
through the shared money helpers, and reported yields floor so
recovery is never overstated. Reports live in
:mod:`sortmark.textiles_reports`.
"""

from __future__ import annotations

from sortmark.errors import ConflictError, ValidationError
from sortmark.money import (
    BP_WHOLE,
    div_half_up,
    ratio_bp,
    require_non_negative,
    require_positive,
)
from sortmark.records import create_record, get_record, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record
from sortmark.validation import require_date, require_percent_bp

REUSE_PRICES_CENTS_PER_KG = {
    "premium": 180,
    "standard": 95,
    "export": 45,
    "downgrade": 12,
}
"""Wear-band price per kilogram of graded garments, in cents."""


def composition_total_bp(cotton_bp: int, polyester_bp: int, wool_bp: int, other_bp: int) -> int:
    """Declared fibre composition summed in basis points."""
    require_percent_bp("cotton_bp", cotton_bp)
    require_percent_bp("polyester_bp", polyester_bp)
    require_percent_bp("wool_bp", wool_bp)
    require_percent_bp("other_bp", other_bp)
    return cotton_bp + polyester_bp + wool_bp + other_bp


def require_composition(cotton_bp: int, polyester_bp: int, wool_bp: int, other_bp: int) -> int:
    """Refuse a composition that does not sum to the whole lot.

    The four shares describe every kilogram received, so a
    total short of or past 10000 basis points means fibre was
    lost or double-counted at the gate and the lot cannot be
    priced or sorted against a blend that does not exist.
    """
    total = composition_total_bp(cotton_bp, polyester_bp, wool_bp, other_bp)
    if total != BP_WHOLE:
        raise ValidationError(f"fibre composition must sum to 10000 bp, got {total}")
    return total


def dominant_fibre(cotton_bp: int, polyester_bp: int, wool_bp: int, other_bp: int) -> str:
    """Largest declared fibre; ties resolve in declaration order."""
    require_composition(cotton_bp, polyester_bp, wool_bp, other_bp)
    shares = (
        ("cotton", cotton_bp),
        ("polyester", polyester_bp),
        ("wool", wool_bp),
        ("other", other_bp),
    )
    return max(shares, key=lambda item: item[1])[0]


def fibre_kg(net_kg: int, share_bp: int) -> int:
    """Kilograms of one fibre in a net lot, rounded half up."""
    require_non_negative("net_kg", net_kg)
    require_percent_bp("share_bp", share_bp)
    return div_half_up(net_kg * share_bp, BP_WHOLE)


def net_kg_after_contamination(gross_kg: int, contamination_bp: int) -> int:
    """Sortable kilograms once contamination is taken out.

    Rounding is half up, once, at the lot: 1,001 kg at 333 bp
    contamination leaves 968 kg, not a floored 967.
    """
    require_non_negative("gross_kg", gross_kg)
    require_percent_bp("contamination_bp", contamination_bp)
    return div_half_up(gross_kg * (BP_WHOLE - contamination_bp), BP_WHOLE)


def contamination_kg(gross_kg: int, contamination_bp: int) -> int:
    """Kilograms rejected as contamination from a gross lot."""
    require_non_negative("gross_kg", gross_kg)
    return gross_kg - net_kg_after_contamination(gross_kg, contamination_bp)


def over_contamination_limit(contamination_bp: int, limit_bp: int) -> bool:
    """Whether contamination passes a source limit; at limit passes."""
    require_percent_bp("contamination_bp", contamination_bp)
    require_percent_bp("limit_bp", limit_bp)
    return contamination_bp > limit_bp


def reuse_grade_for_wear(wear_score_bp: int) -> str:
    """Reuse grade from a wear score in basis points.

    Lightly worn garments sell as premium, sound ones as
    standard, tired but wearable ones for export, and the
    rest downgrade to rag feedstock. Band edges belong to
    the better grade: exactly 2000 bp is still premium.
    """
    require_percent_bp("wear_score_bp", wear_score_bp)
    if wear_score_bp <= 2000:
        return "premium"
    if wear_score_bp <= 4500:
        return "standard"
    if wear_score_bp <= 7000:
        return "export"
    return "downgrade"


def reuse_price_cents_per_kg(reuse_grade: str) -> int:
    """Price per kilogram for a reuse grade, in cents."""
    price = REUSE_PRICES_CENTS_PER_KG.get(reuse_grade)
    if price is None:
        raise ValidationError(f"unknown reuse grade {reuse_grade}")
    return price


def garment_batch_value_cents(weight_kg: int, reuse_grade: str) -> int:
    """Value of a graded garment batch at its band price."""
    require_non_negative("weight_kg", weight_kg)
    return weight_kg * reuse_price_cents_per_kg(reuse_grade)


def average_item_grams(weight_kg: int, item_count: int) -> int:
    """Mean garment weight in grams, rounded half up."""
    require_non_negative("weight_kg", weight_kg)
    require_positive("item_count", item_count)
    return div_half_up(weight_kg * 1000, item_count)


def value_per_item_cents(total_cents: int, item_count: int) -> int:
    """Batch value spread over its garments, rounded half up."""
    require_non_negative("total_cents", total_cents)
    require_positive("item_count", item_count)
    return div_half_up(total_cents, item_count)


def recovered_kg(reuse_kg: int, rag_kg: int, fibre_kg: int) -> int:
    """Kilograms a sorting run recovered across its three outputs."""
    require_non_negative("reuse_kg", reuse_kg)
    require_non_negative("rag_kg", rag_kg)
    require_non_negative("fibre_kg", fibre_kg)
    return reuse_kg + rag_kg + fibre_kg


def sorting_residue_kg(input_kg: int, reuse_kg: int, rag_kg: int, fibre_kg: int) -> int:
    """Unrecovered remainder of a sorting run.

    Outputs past the input are refused rather than reported
    as negative residue, so a run can never recover more
    than the lot that fed it.
    """
    require_non_negative("input_kg", input_kg)
    recovered = recovered_kg(reuse_kg, rag_kg, fibre_kg)
    if recovered > input_kg:
        raise ValidationError("sorting outputs cannot exceed input_kg")
    return input_kg - recovered


def sorting_yield_bp(input_kg: int, reuse_kg: int, rag_kg: int, fibre_kg: int) -> int:
    """Recovered share of sorting input in bp, floored."""
    require_positive("input_kg", input_kg)
    sorting_residue_kg(input_kg, reuse_kg, rag_kg, fibre_kg)
    return ratio_bp(recovered_kg(reuse_kg, rag_kg, fibre_kg), input_kg)


def output_share_bp(output_kg: int, input_kg: int) -> int:
    """One sorting output as a floored bp share of input."""
    require_non_negative("output_kg", output_kg)
    require_positive("input_kg", input_kg)
    if output_kg > input_kg:
        raise ValidationError("output_kg cannot exceed input_kg")
    return ratio_bp(output_kg, input_kg)


def throughput_kg_per_hour(input_kg: int, minutes: int) -> int:
    """Sorting line throughput in kilograms per hour, half up."""
    require_non_negative("input_kg", input_kg)
    require_positive("minutes", minutes)
    return div_half_up(input_kg * 60, minutes)


def rag_waste_kg(input_kg: int, output_kg: int) -> int:
    """Cutting waste from a rag order; output past input refused."""
    require_non_negative("input_kg", input_kg)
    require_non_negative("output_kg", output_kg)
    if output_kg > input_kg:
        raise ValidationError("output_kg cannot exceed input_kg")
    return input_kg - output_kg


def rag_yield_bp(input_kg: int, output_kg: int) -> int:
    """Cut rag share of order input in bp, floored."""
    require_positive("input_kg", input_kg)
    rag_waste_kg(input_kg, output_kg)
    return ratio_bp(output_kg, input_kg)


def rag_value_cents(output_kg: int, price_cents_per_kg: int) -> int:
    """Value of cut rags at the order price per kilogram."""
    require_non_negative("output_kg", output_kg)
    require_non_negative("price_cents_per_kg", price_cents_per_kg)
    return output_kg * price_cents_per_kg


def bale_purity_band_bp(purity_bp: int) -> int:
    """Share of grade price a bale earns at its purity.

    Clean fibre at 9500 bp or better earns the full grade
    price, 8500 bp or better nine tenths, and anything
    dirtier three quarters, so contamination is priced into
    the bale rather than argued over at dispatch.
    """
    require_percent_bp("purity_bp", purity_bp)
    if purity_bp >= 9500:
        return BP_WHOLE
    if purity_bp >= 8500:
        return 9000
    return 7500


def bale_value_cents(weight_kg: int, price_cents_per_kg: int, purity_bp: int) -> int:
    """Bale value at grade price and purity band, half up once.

    The band share applies to the whole bale value in one
    rounding: 333 kg at 41 cents and the 9000 bp band is
    12,288 cents, not a per-kilogram rounding repeated.
    """
    require_non_negative("weight_kg", weight_kg)
    require_non_negative("price_cents_per_kg", price_cents_per_kg)
    band_bp = bale_purity_band_bp(purity_bp)
    return div_half_up(weight_kg * price_cents_per_kg * band_bp, BP_WHOLE)


def effective_price_cents_per_kg(price_cents_per_kg: int, purity_bp: int) -> int:
    """Grade price after the purity band, rounded half up."""
    require_non_negative("price_cents_per_kg", price_cents_per_kg)
    return div_half_up(price_cents_per_kg * bale_purity_band_bp(purity_bp), BP_WHOLE)


def target_attainment_bp(current_kg: int, target_kg: int) -> int:
    """Recovered share of a textile target in bp, floored.

    Uncapped: passing the target reports above 10000, so
    standing is readable from the one number.
    """
    require_non_negative("current_kg", current_kg)
    require_positive("target_kg", target_kg)
    return ratio_bp(current_kg, target_kg)


def target_shortfall_kg(current_kg: int, target_kg: int) -> int:
    """Kilograms still to recover; zero once the target is met."""
    require_non_negative("current_kg", current_kg)
    require_non_negative("target_kg", target_kg)
    return max(target_kg - current_kg, 0)


def target_standing(current_kg: int, target_kg: int) -> str:
    """Target standing: met, on_track, behind or not_started."""
    attainment = target_attainment_bp(current_kg, target_kg)
    if current_kg >= target_kg:
        return "met"
    if current_kg == 0:
        return "not_started"
    if attainment >= 5000:
        return "on_track"
    return "behind"


def weekly_rate_kg(period_kg: int, period_days: int) -> int:
    """A period recovery scaled to a seven-day week, half up."""
    require_non_negative("period_kg", period_kg)
    require_positive("period_days", period_days)
    return div_half_up(period_kg * 7, period_days)


def _record_in_status(
    store: Store,
    registry: SpecRegistry,
    entity: str,
    record_id: int,
    allowed: tuple[str, ...],
    noun: str,
) -> dict[str, object]:
    """Fetch a record, refusing when its status forbids the operation."""
    record = get_record(store, registry, entity, record_id)
    if str(record["status"]) not in allowed:
        raise ConflictError(f"{noun} {record['code']} is {record['status']}")
    return record


def _lot_at_facility(
    store: Store, registry: SpecRegistry, lot_id: int, facility_id: int
) -> dict[str, object]:
    """Fetch a lot, refusing one received at another facility."""
    lot = get_record(store, registry, "textile-lot", lot_id)
    if row_int(lot, "facility_id") != facility_id:
        raise ConflictError(f"textile lot {lot['code']} is at another facility")
    return lot


def receive_textile_lot(
    store: Store,
    registry: SpecRegistry,
    *,
    code: str,
    facility_id: int,
    source_id: int,
    received_on: str,
    gross_kg: int,
    contamination_bp: int,
    cotton_bp: int,
    polyester_bp: int,
    wool_bp: int,
    other_bp: int,
    actor: str = "cli",
) -> dict[str, object]:
    """Receive a textile lot against an active source.

    Composition must sum to the whole lot and net kilograms
    are derived from contamination at the gate. A lot past
    its source contamination limit is still recorded, then
    rejected in the same transaction, so the gate decision
    and the kilograms behind it are never separated.
    """
    require_date("received_on", received_on)
    require_positive("gross_kg", gross_kg)
    require_percent_bp("contamination_bp", contamination_bp)
    require_composition(cotton_bp, polyester_bp, wool_bp, other_bp)
    net_kg = net_kg_after_contamination(gross_kg, contamination_bp)
    with store.transaction():
        source = _record_in_status(
            store, registry, "textile-source", source_id, ("active",), "textile source"
        )
        if row_int(source, "facility_id") != facility_id:
            raise ConflictError(f"textile source {source['code']} is at another facility")
        lot = create_record(
            store,
            registry,
            "textile-lot",
            {
                "code": code,
                "facility_id": facility_id,
                "source_id": source_id,
                "received_on": received_on,
                "gross_kg": gross_kg,
                "contamination_bp": contamination_bp,
                "net_kg": net_kg,
                "cotton_bp": cotton_bp,
                "polyester_bp": polyester_bp,
                "wool_bp": wool_bp,
                "other_bp": other_bp,
            },
            actor=actor,
        )
        rejected = over_contamination_limit(
            contamination_bp, row_int(source, "contamination_limit_bp")
        )
        if rejected:
            lot = transition_record(
                store, registry, "textile-lot", row_int(lot, "id"), "rejected", actor=actor
            )
    return {
        "lot": lot,
        "net_kg": net_kg,
        "contamination_kg": gross_kg - net_kg,
        "dominant_fibre": dominant_fibre(cotton_bp, polyester_bp, wool_bp, other_bp),
        "cotton_kg": fibre_kg(net_kg, cotton_bp),
        "rejected": rejected,
    }


def record_sorting_run(
    store: Store,
    registry: SpecRegistry,
    *,
    code: str,
    facility_id: int,
    lot_id: int,
    run_on: str,
    input_kg: int,
    reuse_kg: int,
    rag_kg: int,
    fibre_kg: int,
    minutes: int,
    actor: str = "cli",
) -> dict[str, object]:
    """Sort a received lot into reuse, rag and fibre outputs.

    Input cannot pass the lot net weight, outputs cannot pass
    the input, and the lot moves to sorted in the same
    transaction, so a lot is sorted exactly once and its
    residue is the remainder nobody claimed.
    """
    require_date("run_on", run_on)
    require_positive("input_kg", input_kg)
    require_positive("minutes", minutes)
    residue_kg = sorting_residue_kg(input_kg, reuse_kg, rag_kg, fibre_kg)
    yield_bp = sorting_yield_bp(input_kg, reuse_kg, rag_kg, fibre_kg)
    throughput = throughput_kg_per_hour(input_kg, minutes)
    with store.transaction():
        lot = _lot_at_facility(store, registry, lot_id, facility_id)
        if str(lot["status"]) != "received":
            raise ConflictError(f"textile lot {lot['code']} is {lot['status']}")
        if input_kg > row_int(lot, "net_kg"):
            raise ConflictError(
                f"textile lot {lot['code']} nets {row_int(lot, 'net_kg')} kg, "
                f"cannot sort {input_kg}"
            )
        run = create_record(
            store,
            registry,
            "sorting-line-run",
            {
                "code": code,
                "facility_id": facility_id,
                "lot_id": lot_id,
                "run_on": run_on,
                "input_kg": input_kg,
                "reuse_kg": reuse_kg,
                "rag_kg": rag_kg,
                "fibre_kg": fibre_kg,
                "residue_kg": residue_kg,
                "minutes": minutes,
                "yield_bp": yield_bp,
                "throughput_kg_per_hour": throughput,
            },
            actor=actor,
        )
        lot = transition_record(store, registry, "textile-lot", lot_id, "sorted", actor=actor)
    return {
        "run": run,
        "lot": lot,
        "recovered_kg": recovered_kg(reuse_kg, rag_kg, fibre_kg),
        "residue_kg": residue_kg,
        "yield_bp": yield_bp,
        "reuse_share_bp": output_share_bp(reuse_kg, input_kg),
        "throughput_kg_per_hour": throughput,
    }


def void_sorting_run(
    store: Store,
    registry: SpecRegistry,
    run_id: int,
    *,
    actor: str = "cli",
) -> dict[str, object]:
    """Void a sorting run, returning its lot to received.

    The void and the lot transition land together, so a lot
    never stays sorted by a run that no longer counts. A lot
    already processed cannot be reopened by voiding.
    """
    with store.transaction():
        run = get_record(store, registry, "sorting-line-run", run_id)
        if str(run["status"]) == "void":
            raise ConflictError(f"sorting run {run['code']} is already void")
        lot_id = row_int(run, "lot_id")
        lot = _record_in_status(store, registry, "textile-lot", lot_id, ("sorted",), "textile lot")
        voided = transition_record(store, registry, "sorting-line-run", run_id, "void", actor=actor)
        lot = transition_record(store, registry, "textile-lot", lot_id, "received", actor=actor)
    return {"run": voided, "lot": lot, "input_kg": row_int(run, "input_kg")}
