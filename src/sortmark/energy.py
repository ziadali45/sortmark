"""Energy and utilities: readings, tariffs, bills, allocations.

Exact integer arithmetic through :mod:`sortmark.money`, rounded
half-up once. Consumption is integer kWh from register deltas
with rollover handling; tariff prices are milli-cents per kWh;
allocations use largest remainder so parts sum exactly to the
bill. Multi-step operations run in one transaction through the
declared transitions. Periodic operations and reports live in
:mod:`sortmark.energy_reports`.
"""

from __future__ import annotations

from dataclasses import dataclass

from sortmark.energy_allocation import (
    CarbonFigures,
    allocate_largest_remainder,
    carbon_figures,
    certificate_coverage_bp,
    certificate_remaining_kwh,
    cost_per_tonne_cents,
    share_bp_of_weights,
)
from sortmark.errors import ConflictError, ValidationError
from sortmark.money import div_half_up, ratio_bp
from sortmark.money import require_non_negative as _require_non_negative
from sortmark.money import require_positive as _require_positive
from sortmark.records import create_record, get_record, list_all_records, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record, update_record
from sortmark.validation import days_between, require_date

__all__ = [
    "CarbonFigures",
    "allocate_largest_remainder",
    "carbon_figures",
    "certificate_coverage_bp",
    "certificate_remaining_kwh",
    "cost_per_tonne_cents",
    "share_bp_of_weights",
]


def consumption_delta_kwh(
    previous_register_kwh: int,
    register_kwh: int,
    *,
    rollover_modulus_kwh: int = 0,
    multiplier: int = 1,
) -> int:
    """kWh between register values, handling rollover.

    With a modulus a falling register wraps (distance to the
    modulus plus the new value); without one it is an error.
    Values must lie below the modulus; multiplier scales delta.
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

    Milli-cent products are summed and rounded half-up once.
    """
    _require_non_negative("kwh", kwh)
    _require_non_negative("band1_limit_kwh", band1_limit_kwh)
    _require_non_negative("band1_millicents_per_kwh", band1_millicents_per_kwh)
    _require_non_negative("band2_millicents_per_kwh", band2_millicents_per_kwh)
    band1_kwh = min(kwh, band1_limit_kwh)
    band2_kwh = kwh - band1_kwh
    millicents = band1_kwh * band1_millicents_per_kwh
    millicents += band2_kwh * band2_millicents_per_kwh
    cents = div_half_up(millicents, 1000)
    return BandCharge(band1_kwh=band1_kwh, band2_kwh=band2_kwh, energy_cents=cents)


def standing_charge_cents(days: int, cents_per_day: int) -> int:
    """Standing charge for ``days`` at a daily rate, exact cents."""
    _require_non_negative("days", days)
    _require_non_negative("cents_per_day", cents_per_day)
    return days * cents_per_day


def load_factor_bp(kwh: int, *, peak_kw: int, hours: int) -> int:
    """Average demand as floored bp of peak; zero peak/hours is 0."""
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
    """Peak demand charge and excess kW: contracted kW at the
    rate, excess at ``excess_demand_bp`` of it, half-up once."""
    _require_non_negative("peak_kw", peak_kw)
    _require_non_negative("contracted_kw", contracted_kw)
    _require_non_negative("demand_cents_per_kw", demand_cents_per_kw)
    _require_non_negative("excess_demand_bp", excess_demand_bp)
    excess_kw = max(0, peak_kw - contracted_kw)
    contracted_charge = min(peak_kw, contracted_kw) * demand_cents_per_kw
    excess_milli = excess_kw * demand_cents_per_kw * excess_demand_bp
    excess_charge = div_half_up(excess_milli, 10_000)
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
    """Expected bill: bands + standing + demand, then tax half-up."""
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
    """Signed variance cents and bp of expected, half away from
    zero; zero expected with a bill reports 10000 bp."""
    _require_non_negative("billed_cents", billed_cents)
    _require_non_negative("expected_cents", expected_cents)
    variance_cents = billed_cents - expected_cents
    if expected_cents == 0:
        return variance_cents, 10_000 if billed_cents else 0
    return variance_cents, div_half_up(variance_cents * 10_000, expected_cents)


def _meter_readings(store: Store, reg: SpecRegistry, meter_id: int) -> list[dict[str, object]]:
    return list_all_records(store, reg, "meter-reading", filters={"meter_id": meter_id})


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
    """Record a reading; duplicate checks and write share one transaction."""
    with store.transaction():
        return _record_reading(
            store,
            registry,
            code=code,
            meter_id=meter_id,
            read_on=read_on,
            register_kwh=register_kwh,
            kind=kind,
            actor=actor,
        )


def _record_reading(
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
    """Record a reading on an active meter, computing consumption
    from the latest prior live reading; first is a zero baseline.
    A second live reading on the same date is refused."""
    require_date("read_on", read_on)
    _require_non_negative("register_kwh", register_kwh)
    meter = get_record(store, registry, "energy-meter", meter_id)
    if str(meter["status"]) != "active":
        raise ConflictError(f"meter {meter['code']} is {meter['status']}, not active")
    if read_on < str(meter["installed_on"]):
        raise ConflictError(f"reading {read_on} predates meter {meter['code']} install")
    prior = [
        row for row in _meter_readings(store, registry, meter_id) if str(row["status"]) != "void"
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
    """Verify a recorded reading; only verified kWh bills reconcile.

    The status check runs inside the write transaction so the
    reading cannot move between check and transition.
    """
    with store.transaction():
        reading = get_record(store, registry, "meter-reading", reading_id)
        if str(reading["status"]) != "recorded":
            raise ConflictError(f"reading {reading['code']} is {reading['status']}, not recorded")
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
        if str(row["status"]) == "verified" and period_start <= str(row["read_on"]) <= period_end
    )


def activate_tariff(
    store: Store, registry: SpecRegistry, tariff_id: int, *, actor: str = "cli"
) -> dict[str, object]:
    """Activate a draft tariff, retiring any other active tariff
    for the same facility and utility in one transaction."""
    tariff = get_record(store, registry, "utility-tariff", tariff_id)
    if str(tariff["status"]) != "draft":
        raise ConflictError(f"tariff {tariff['code']} is {tariff['status']}, not draft")
    period_days(str(tariff["starts_on"]), str(tariff["ends_on"]))
    facility_id = row_int(tariff, "facility_id")
    others = list_all_records(
        store, registry, "utility-tariff", filters={"facility_id": facility_id}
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
    """Reconcile a received/disputed bill: price verified metered
    kWh through its tariff, store variance, reconcile within
    ``tolerance_bp`` else dispute, all in one transaction."""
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
    variance_cents, variance_bp = bill_variance(row_int(bill, "billed_cents"), expected.total_cents)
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
        return transition_record(store, registry, "utility-bill", bill_id, target, actor=actor)
