"""Energy and utilities: readings, tariffs, bills, allocations.

Every figure is exact integer arithmetic through
:mod:`sortmark.money`, rounded half-up once where a division
produces cents. Consumption is integer kWh derived from register
deltas with rollover handling; tariff unit prices are integer
milli-cents per kWh so band pricing never loses a fraction of a
cent before the single final rounding; allocation shares use the
largest-remainder method so allocated cents and kWh sum exactly
to the bill. Multi-step operations run in one transaction and
move records only through their declared status transitions, so
a refused step leaves no half-allocated bill or half-retired
certificate behind. Reports live in
:mod:`sortmark.energy_reports`.
"""

from __future__ import annotations

from dataclasses import dataclass

from sortmark.errors import ConflictError, ValidationError
from sortmark.money import div_half_up, ratio_bp
from sortmark.money import require_non_negative as _require_non_negative
from sortmark.records import create_record, get_record, list_records, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record, update_record
from sortmark.validation import days_between, require_date


def _require_positive(name: str, value: int) -> int:
    _require_non_negative(name, value)
    if value == 0:
        raise ValidationError(f"{name} must be positive")
    return value


def consumption_delta_kwh(
    previous_register_kwh: int,
    register_kwh: int,
    *,
    rollover_modulus_kwh: int = 0,
    multiplier: int = 1,
) -> int:
    """kWh between two register values, handling register rollover.

    With a modulus (a five-dial register wraps at 100000) a
    falling register is a wrap: consumption is the distance to
    the modulus plus the new value. Without one, a falling
    register is an error rather than negative consumption.
    Register values must lie below the modulus when one is set.
    The multiplier (current-transformer ratio) scales the delta.
    """
    _require_non_negative("previous_register_kwh", previous_register_kwh)
    _require_non_negative("register_kwh", register_kwh)
    _require_non_negative("rollover_modulus_kwh", rollover_modulus_kwh)
    _require_positive("multiplier", multiplier)
    if rollover_modulus_kwh:
        for name, value in (
            ("previous_register_kwh", previous_register_kwh),
            ("register_kwh", register_kwh),
        ):
            if value >= rollover_modulus_kwh:
                raise ValidationError(f"{name} must be below the rollover modulus")
    if register_kwh >= previous_register_kwh:
        delta = register_kwh - previous_register_kwh
    elif rollover_modulus_kwh:
        delta = rollover_modulus_kwh - previous_register_kwh + register_kwh
    else:
        raise ValidationError("register fell with no rollover modulus set")
    return delta * multiplier


def period_days(period_start: str, period_end: str) -> int:
    """Inclusive days in a billing period; end must not precede start."""
    require_date("period_start", period_start)
    require_date("period_end", period_end)
    days = days_between("period_start", period_start, "period_end", period_end) + 1
    if days < 1:
        raise ValidationError("period_end must not be before period_start")
    return days


@dataclass(frozen=True)
class BandCharge:
    """Two-band tariff pricing for one quantity of kWh."""

    band1_kwh: int
    band2_kwh: int
    energy_cents: int


def band_charge_cents(
    kwh: int,
    *,
    band1_limit_kwh: int,
    band1_millicents_per_kwh: int,
    band2_millicents_per_kwh: int,
) -> BandCharge:
    """Price ``kwh`` across two bands, exact to the cent.

    The first ``band1_limit_kwh`` price at band 1, the rest at
    band 2; a zero limit prices everything at band 2. Milli-cent
    products are summed first and rounded half-up once, so the
    total reproduces from the inputs with no per-band rounding.
    """
    _require_non_negative("kwh", kwh)
    _require_non_negative("band1_limit_kwh", band1_limit_kwh)
    _require_non_negative("band1_millicents_per_kwh", band1_millicents_per_kwh)
    _require_non_negative("band2_millicents_per_kwh", band2_millicents_per_kwh)
    band1_kwh = min(kwh, band1_limit_kwh)
    band2_kwh = kwh - band1_kwh
    millicents = (
        band1_kwh * band1_millicents_per_kwh + band2_kwh * band2_millicents_per_kwh
    )
    return BandCharge(
        band1_kwh=band1_kwh,
        band2_kwh=band2_kwh,
        energy_cents=div_half_up(millicents, 1000),
    )


def standing_charge_cents(days: int, cents_per_day: int) -> int:
    """Standing charge for ``days`` at a daily rate, exact cents."""
    _require_non_negative("days", days)
    _require_non_negative("cents_per_day", cents_per_day)
    return days * cents_per_day


def load_factor_bp(kwh: int, *, peak_kw: int, hours: int) -> int:
    """Average demand as basis points of peak demand, floored.

    ``kwh`` over ``hours`` against a ``peak_kw`` ceiling: a flat
    load scores 10000, a spiky sorting line far less. Zero peak
    or hours report zero rather than dividing.
    """
    _require_non_negative("kwh", kwh)
    _require_non_negative("peak_kw", peak_kw)
    _require_non_negative("hours", hours)
    return ratio_bp(kwh, peak_kw * hours)


def demand_charge_cents(
    peak_kw: int,
    *,
    contracted_kw: int,
    demand_cents_per_kw: int,
    excess_demand_bp: int = 15000,
) -> tuple[int, int]:
    """Peak demand charge and excess kW for one billing period.

    Contracted capacity prices at the demand rate; kW above it
    price at ``excess_demand_bp`` of that rate (15000 bp is one
    and a half times), rounded half-up once on the excess part.
    Returns ``(charge_cents, excess_kw)``.
    """
    _require_non_negative("peak_kw", peak_kw)
    _require_non_negative("contracted_kw", contracted_kw)
    _require_non_negative("demand_cents_per_kw", demand_cents_per_kw)
    _require_non_negative("excess_demand_bp", excess_demand_bp)
    excess_kw = max(0, peak_kw - contracted_kw)
    contracted_charge = min(peak_kw, contracted_kw) * demand_cents_per_kw
    excess_charge = div_half_up(
        excess_kw * demand_cents_per_kw * excess_demand_bp, 10_000
    )
    return contracted_charge + excess_charge, excess_kw


@dataclass(frozen=True)
class ExpectedBill:
    """What a bill should cost, itemised in exact cents."""

    energy_cents: int
    standing_cents: int
    demand_cents: int
    tax_cents: int
    total_cents: int
    excess_kw: int


def expected_bill_cents(
    *,
    kwh: int,
    days: int,
    peak_kw: int,
    contracted_kw: int,
    band1_limit_kwh: int,
    band1_millicents_per_kwh: int,
    band2_millicents_per_kwh: int,
    standing_charge_cents_per_day: int,
    demand_cents_per_kw: int,
    excess_demand_bp: int,
    tax_bp: int,
) -> ExpectedBill:
    """Expected bill: bands + standing + demand, then tax on the sum.

    Tax is ``tax_bp`` of the pre-tax total, rounded half-up once.
    """
    if isinstance(tax_bp, bool) or not isinstance(tax_bp, int) or not 0 <= tax_bp <= 10_000:
        raise ValidationError("tax_bp must be between 0 and 10000")
    bands = band_charge_cents(
        kwh,
        band1_limit_kwh=band1_limit_kwh,
        band1_millicents_per_kwh=band1_millicents_per_kwh,
        band2_millicents_per_kwh=band2_millicents_per_kwh,
    )
    standing = standing_charge_cents(days, standing_charge_cents_per_day)
    demand, excess_kw = demand_charge_cents(
        peak_kw,
        contracted_kw=contracted_kw,
        demand_cents_per_kw=demand_cents_per_kw,
        excess_demand_bp=excess_demand_bp,
    )
    pre_tax = bands.energy_cents + standing + demand
    tax = div_half_up(pre_tax * tax_bp, 10_000)
    return ExpectedBill(
        energy_cents=bands.energy_cents,
        standing_cents=standing,
        demand_cents=demand,
        tax_cents=tax,
        total_cents=pre_tax + tax,
        excess_kw=excess_kw,
    )


def bill_variance(billed_cents: int, expected_cents: int) -> tuple[int, int]:
    """Signed variance in cents and basis points of expected.

    Basis points round half away from zero; a zero expected bill
    reports zero bp when nothing was billed and 10000 bp when
    something was, so an unexpected bill always looks material.
    """
    _require_non_negative("billed_cents", billed_cents)
    _require_non_negative("expected_cents", expected_cents)
    variance_cents = billed_cents - expected_cents
    if expected_cents == 0:
        return variance_cents, 10_000 if billed_cents else 0
    return variance_cents, div_half_up(variance_cents * 10_000, expected_cents)


def allocate_largest_remainder(total: int, weights: tuple[int, ...]) -> tuple[int, ...]:
    """Split ``total`` by ``weights`` so the parts sum exactly.

    Each part floors its exact share; the leftover units go one
    each to the largest fractional remainders, ties broken by
    position, so the split is deterministic and reproducible.
    Zero-weight entries receive zero unless every weight is zero,
    which is refused: there is no basis to split on.
    """
    _require_non_negative("total", total)
    if not weights:
        raise ValidationError("weights must not be empty")
    for weight in weights:
        _require_non_negative("weight", weight)
    weight_sum = sum(weights)
    if weight_sum == 0:
        raise ValidationError("weights must not all be zero")
    floors = [total * weight // weight_sum for weight in weights]
    remainders = [total * weight % weight_sum for weight in weights]
    leftover = total - sum(floors)
    order = sorted(range(len(weights)), key=lambda i: (-remainders[i], i))
    for index in order[:leftover]:
        floors[index] += 1
    return tuple(floors)


def share_bp_of_weights(weights: tuple[int, ...]) -> tuple[int, ...]:
    """Weights as basis-point shares summing to exactly 10000."""
    return allocate_largest_remainder(10_000, weights)


def certificate_remaining_kwh(quantity_kwh: int, retired_kwh: int) -> int:
    """Unretired kWh on a certificate; over-retirement is an error."""
    _require_non_negative("quantity_kwh", quantity_kwh)
    _require_non_negative("retired_kwh", retired_kwh)
    if retired_kwh > quantity_kwh:
        raise ValidationError("retired_kwh exceeds certificate quantity_kwh")
    return quantity_kwh - retired_kwh


def certificate_coverage_bp(retired_kwh: int, consumption_kwh: int) -> int:
    """Retired certificates as floored bp of consumption kWh."""
    _require_non_negative("retired_kwh", retired_kwh)
    _require_non_negative("consumption_kwh", consumption_kwh)
    return ratio_bp(retired_kwh, consumption_kwh)


@dataclass(frozen=True)
class CarbonFigures:
    """Carbon totals for one period, exact integer grams."""

    co2_grams: int
    co2_kg: int
    intensity_g_per_tonne: int
    milli_kwh_per_tonne: int


def carbon_figures(
    *,
    energy_kwh: int,
    processed_kg: int,
    emission_factor_g_per_kwh: int,
) -> CarbonFigures:
    """CO2 and intensity per tonne processed for one period.

    Grams are ``energy_kwh`` times the emission factor, exact.
    Intensity divides grams by processed tonnes
    (``processed_kg`` / 1000), rounded half-up; energy intensity
    is milli-kWh per tonne on the same basis. Zero processed
    weight reports zero intensities rather than dividing, while
    the gram total still stands.
    """
    _require_non_negative("energy_kwh", energy_kwh)
    _require_non_negative("processed_kg", processed_kg)
    _require_non_negative("emission_factor_g_per_kwh", emission_factor_g_per_kwh)
    co2_grams = energy_kwh * emission_factor_g_per_kwh
    if processed_kg == 0:
        intensity = 0
        milli_kwh = 0
    else:
        intensity = div_half_up(co2_grams * 1000, processed_kg)
        milli_kwh = div_half_up(energy_kwh * 1_000_000, processed_kg)
    return CarbonFigures(
        co2_grams=co2_grams,
        co2_kg=div_half_up(co2_grams, 1000),
        intensity_g_per_tonne=intensity,
        milli_kwh_per_tonne=milli_kwh,
    )


def cost_per_tonne_cents(total_cents: int, processed_kg: int) -> int:
    """Energy cost in cents per tonne processed, half-up.

    Zero processed weight reports zero rather than dividing.
    """
    _require_non_negative("total_cents", total_cents)
    _require_non_negative("processed_kg", processed_kg)
    if processed_kg == 0:
        return 0
    return div_half_up(total_cents * 1000, processed_kg)


def _meter_readings(
    store: Store, registry: SpecRegistry, meter_id: int
) -> list[dict[str, object]]:
    return list_records(
        store, registry, "meter-reading", filters={"meter_id": meter_id}, limit=1000
    )


def record_reading(
    store: Store,
    registry: SpecRegistry,
    *,
    code: str,
    meter_id: int,
    read_on: str,
    register_kwh: int,
    kind: str = "actual",
    actor: str = "cli",
) -> dict[str, object]:
    """Record a register reading and compute its consumption.

    The meter must be active. Consumption is the delta from the
    latest non-void reading before ``read_on`` (rollover-aware,
    multiplier applied); the first reading is a baseline with
    zero consumption. A second live reading on the same date is
    refused, so a period's metered kWh never double-counts.
    """
    require_date("read_on", read_on)
    _require_non_negative("register_kwh", register_kwh)
    meter = get_record(store, registry, "energy-meter", meter_id)
    if str(meter["status"]) != "active":
        raise ConflictError(f"meter {meter['code']} is {meter['status']}, not active")
    if read_on < str(meter["installed_on"]):
        raise ConflictError(f"reading {read_on} predates meter {meter['code']} install")
    prior = [
        row
        for row in _meter_readings(store, registry, meter_id)
        if str(row["status"]) != "void"
    ]
    if any(str(row["read_on"]) == read_on for row in prior):
        raise ConflictError(f"meter {meter['code']} already has a reading on {read_on}")
    earlier = [row for row in prior if str(row["read_on"]) < read_on]
    if earlier:
        previous = max(earlier, key=lambda row: (str(row["read_on"]), row_int(row, "id")))
        previous_register = row_int(previous, "register_kwh")
        consumption = consumption_delta_kwh(
            previous_register,
            register_kwh,
            rollover_modulus_kwh=row_int(meter, "rollover_modulus_kwh"),
            multiplier=row_int(meter, "multiplier"),
        )
    else:
        previous_register = register_kwh
        consumption = 0
        # Still validate the register against the modulus.
        consumption_delta_kwh(
            register_kwh,
            register_kwh,
            rollover_modulus_kwh=row_int(meter, "rollover_modulus_kwh"),
            multiplier=row_int(meter, "multiplier"),
        )
    with store.transaction():
        return create_record(
            store,
            registry,
            "meter-reading",
            {
                "code": code,
                "meter_id": meter_id,
                "read_on": read_on,
                "register_kwh": register_kwh,
                "previous_register_kwh": previous_register,
                "consumption_kwh": consumption,
                "kind": kind,
            },
            actor=actor,
        )


def verify_reading(
    store: Store, registry: SpecRegistry, reading_id: int, *, actor: str = "cli"
) -> dict[str, object]:
    """Verify a recorded reading; only verified kWh bills reconcile."""
    reading = get_record(store, registry, "meter-reading", reading_id)
    if str(reading["status"]) != "recorded":
        raise ConflictError(
            f"reading {reading['code']} is {reading['status']}, not recorded"
        )
    with store.transaction():
        return transition_record(
            store, registry, "meter-reading", reading_id, "verified", actor=actor
        )


def metered_kwh(
    store: Store,
    registry: SpecRegistry,
    meter_id: int,
    *,
    period_start: str,
    period_end: str,
) -> int:
    """Verified consumption kWh read inside a period, inclusive."""
    period_days(period_start, period_end)
    return sum(
        row_int(row, "consumption_kwh")
        for row in _meter_readings(store, registry, meter_id)
        if str(row["status"]) == "verified"
        and period_start <= str(row["read_on"]) <= period_end
    )


def activate_tariff(
    store: Store, registry: SpecRegistry, tariff_id: int, *, actor: str = "cli"
) -> dict[str, object]:
    """Activate a draft tariff, retiring the one it replaces.

    Any other active tariff for the same facility and utility is
    retired in the same transaction, so exactly one tariff prices
    a utility at a facility at any moment. The tariff term must
    not end before it starts.
    """
    tariff = get_record(store, registry, "utility-tariff", tariff_id)
    if str(tariff["status"]) != "draft":
        raise ConflictError(f"tariff {tariff['code']} is {tariff['status']}, not draft")
    period_days(str(tariff["starts_on"]), str(tariff["ends_on"]))
    others = list_records(
        store,
        registry,
        "utility-tariff",
        filters={"facility_id": row_int(tariff, "facility_id")},
        limit=1000,
    )
    with store.transaction():
        for other in others:
            if (
                row_int(other, "id") != tariff_id
                and str(other["utility"]) == str(tariff["utility"])
                and str(other["status"]) == "active"
            ):
                transition_record(
                    store,
                    registry,
                    "utility-tariff",
                    row_int(other, "id"),
                    "retired",
                    actor=actor,
                )
        return transition_record(
            store, registry, "utility-tariff", tariff_id, "active", actor=actor
        )


def reconcile_bill(
    store: Store,
    registry: SpecRegistry,
    bill_id: int,
    *,
    tolerance_bp: int = 200,
    actor: str = "cli",
) -> dict[str, object]:
    """Reconcile a received or disputed bill against metered kWh.

    Expected cents price the metered (verified) consumption
    through the bill's tariff for the inclusive period, with the
    meter's contracted kW and the bill's peak kW. Variance is
    billed minus expected; within ``tolerance_bp`` either way the
    bill reconciles, beyond it the bill is disputed. Metered,
    expected and variance figures are stored in the same
    transaction as the status move.
    """
    _require_non_negative("tolerance_bp", tolerance_bp)
    bill = get_record(store, registry, "utility-bill", bill_id)
    if str(bill["status"]) not in ("received", "disputed"):
        raise ConflictError(f"bill {bill['code']} is {bill['status']}, not reconcilable")
    meter = get_record(store, registry, "energy-meter", row_int(bill, "meter_id"))
    tariff = get_record(store, registry, "utility-tariff", row_int(bill, "tariff_id"))
    if str(tariff["utility"]) != str(meter["utility"]):
        raise ConflictError(
            f"tariff {tariff['code']} prices {tariff['utility']}, "
            f"meter {meter['code']} measures {meter['utility']}"
        )
    days = period_days(str(bill["period_start"]), str(bill["period_end"]))
    metered = metered_kwh(
        store,
        registry,
        row_int(bill, "meter_id"),
        period_start=str(bill["period_start"]),
        period_end=str(bill["period_end"]),
    )
    expected = expected_bill_cents(
        kwh=metered,
        days=days,
        peak_kw=row_int(bill, "peak_kw"),
        contracted_kw=row_int(meter, "contracted_kw"),
        band1_limit_kwh=row_int(tariff, "band1_limit_kwh"),
        band1_millicents_per_kwh=row_int(tariff, "band1_millicents_per_kwh"),
        band2_millicents_per_kwh=row_int(tariff, "band2_millicents_per_kwh"),
        standing_charge_cents_per_day=row_int(tariff, "standing_charge_cents_per_day"),
        demand_cents_per_kw=row_int(tariff, "demand_cents_per_kw"),
        excess_demand_bp=row_int(tariff, "excess_demand_bp"),
        tax_bp=row_int(tariff, "tax_bp"),
    )
    variance_cents, variance_bp = bill_variance(
        row_int(bill, "billed_cents"), expected.total_cents
    )
    target = "reconciled" if abs(variance_bp) <= tolerance_bp else "disputed"
    with store.transaction():
        update_record(
            store,
            registry,
            "utility-bill",
            bill_id,
            {
                "metered_kwh": metered,
                "expected_cents": expected.total_cents,
                "variance_cents": variance_cents,
                "variance_bp": variance_bp,
            },
            actor=actor,
        )
        if str(bill["status"]) == target:
            return get_record(store, registry, "utility-bill", bill_id)
        return transition_record(
            store, registry, "utility-bill", bill_id, target, actor=actor
        )
