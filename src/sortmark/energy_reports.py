"""Energy periodic operations and reports.

Allocating bills, demand events, certificate retirement, carbon
posting, certificate sweeping, meter replacement and target
evaluation each run in one transaction through the declared
transitions. Reports aggregate in SQL and only divide in Python.
Void and waived records never count.
"""

from __future__ import annotations

from dataclasses import dataclass

from sortmark.energy import (
    allocate_largest_remainder,
    carbon_figures,
    certificate_coverage_bp,
    certificate_remaining_kwh,
    cost_per_tonne_cents,
    demand_charge_cents,
    period_days,
    share_bp_of_weights,
)
from sortmark.errors import ConflictError, ValidationError
from sortmark.money import div_half_up, ratio_bp
from sortmark.money import require_non_negative as _require_non_negative
from sortmark.records import create_record, get_record, list_all_records, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record, update_record
from sortmark.validation import require_date, require_month, require_text


def approve_bill(
    store: Store, registry: SpecRegistry, bill_id: int, *, actor: str = "cli"
) -> dict[str, object]:
    """Approve a reconciled bill for payment."""
    bill = get_record(store, registry, "utility-bill", bill_id)
    if str(bill["status"]) != "reconciled":
        raise ConflictError(f"bill {bill['code']} is {bill['status']}, not reconciled")
    with store.transaction():
        return transition_record(store, registry, "utility-bill", bill_id, "approved", actor=actor)


def pay_bill(
    store: Store, registry: SpecRegistry, bill_id: int, *, actor: str = "cli"
) -> dict[str, object]:
    """Mark an approved bill paid; disputed bills never pay."""
    bill = get_record(store, registry, "utility-bill", bill_id)
    if str(bill["status"]) != "approved":
        raise ConflictError(f"bill {bill['code']} is {bill['status']}, not approved")
    with store.transaction():
        return transition_record(store, registry, "utility-bill", bill_id, "paid", actor=actor)


@dataclass(frozen=True)
class AllocationShare:
    """One cost centre's weight in a bill allocation."""

    code: str
    cost_centre: str
    weight: int
    line_id: int | None = None


def allocate_bill(
    store: Store,
    registry: SpecRegistry,
    bill_id: int,
    shares: tuple[AllocationShare, ...],
    *,
    actor: str = "cli",
) -> list[dict[str, object]]:
    """Split a reconciled/approved bill across cost centres by
    weight (largest remainder, sums exact), created and posted in
    one transaction. Live allocations block re-allocation."""
    if not shares:
        raise ValidationError("shares must not be empty")
    centres = [require_text("cost_centre", share.cost_centre) for share in shares]
    if len(set(centres)) != len(centres):
        raise ValidationError("cost_centre values must be distinct")
    bill = get_record(store, registry, "utility-bill", bill_id)
    if str(bill["status"]) not in ("reconciled", "approved"):
        raise ConflictError(f"bill {bill['code']} is {bill['status']}, not allocatable")
    existing = list_all_records(store, registry, "energy-allocation", filters={"bill_id": bill_id})
    if any(str(row["status"]) != "void" for row in existing):
        raise ConflictError(f"bill {bill['code']} already has allocations")
    weights = tuple(share.weight for share in shares)
    cents = allocate_largest_remainder(row_int(bill, "billed_cents"), weights)
    kwh = allocate_largest_remainder(row_int(bill, "metered_kwh"), weights)
    share_bp = share_bp_of_weights(weights)
    posted: list[dict[str, object]] = []
    with store.transaction():
        for share, centre, cent, kilo, bp in zip(
            shares, centres, cents, kwh, share_bp, strict=True
        ):
            values: dict[str, object] = {
                "code": share.code,
                "bill_id": bill_id,
                "cost_centre": centre,
                "weight": share.weight,
                "share_bp": bp,
                "allocated_kwh": kilo,
                "allocated_cents": cent,
            }
            if share.line_id is not None:
                values["line_id"] = share.line_id
            created = create_record(store, registry, "energy-allocation", values, actor=actor)
            posted.append(
                transition_record(
                    store,
                    registry,
                    "energy-allocation",
                    row_int(created, "id"),
                    "posted",
                    actor=actor,
                )
            )
    return posted


def record_demand_event(
    store: Store,
    registry: SpecRegistry,
    *,
    code: str,
    meter_id: int,
    occurred_on: str,
    peak_kw: int,
    duration_minutes: int = 0,
    demand_cents_per_kw: int,
    excess_demand_bp: int = 15000,
    actor: str = "cli",
) -> dict[str, object]:
    """Record a peak demand event; ``charge_cents`` is the excess
    part only. At/below contracted capacity charges zero."""
    require_date("occurred_on", occurred_on)
    _require_non_negative("duration_minutes", duration_minutes)
    meter = get_record(store, registry, "energy-meter", meter_id)
    contracted_kw = row_int(meter, "contracted_kw")
    total, excess_kw = demand_charge_cents(
        peak_kw,
        contracted_kw=contracted_kw,
        demand_cents_per_kw=demand_cents_per_kw,
        excess_demand_bp=excess_demand_bp,
    )
    charge = total - min(peak_kw, contracted_kw) * demand_cents_per_kw
    with store.transaction():
        return create_record(
            store,
            registry,
            "demand-event",
            {
                "code": code,
                "meter_id": meter_id,
                "occurred_on": occurred_on,
                "peak_kw": peak_kw,
                "contracted_kw": contracted_kw,
                "excess_kw": excess_kw,
                "duration_minutes": duration_minutes,
                "charge_cents": charge,
            },
            actor=actor,
        )


def retire_certificate(
    store: Store,
    registry: SpecRegistry,
    certificate_id: int,
    *,
    kwh: int,
    retired_on: str,
    actor: str = "cli",
) -> dict[str, object]:
    """Retire ``kwh`` of a held certificate, partly or in full;
    after expiry or beyond remaining quantity is refused."""
    require_date("retired_on", retired_on)
    if isinstance(kwh, bool) or not isinstance(kwh, int) or kwh <= 0:
        raise ValidationError("kwh must be a positive integer")
    cert = get_record(store, registry, "renewable-certificate", certificate_id)
    if str(cert["status"]) != "held":
        raise ConflictError(f"certificate {cert['code']} is {cert['status']}, not held")
    if retired_on > str(cert["expires_on"]):
        raise ConflictError(f"certificate {cert['code']} expired {cert['expires_on']}")
    remaining = certificate_remaining_kwh(
        row_int(cert, "quantity_kwh"), row_int(cert, "retired_kwh")
    )
    if kwh > remaining:
        raise ConflictError(f"certificate {cert['code']} has {remaining} kWh remaining, not {kwh}")
    retired = row_int(cert, "retired_kwh") + kwh
    with store.transaction():
        updated = update_record(
            store,
            registry,
            "renewable-certificate",
            certificate_id,
            {"retired_kwh": retired, "retired_on": retired_on},
            actor=actor,
        )
        if retired == row_int(cert, "quantity_kwh"):
            updated = transition_record(
                store, registry, "renewable-certificate", certificate_id, "retired", actor=actor
            )
    return updated


def post_carbon_entry(
    store: Store,
    registry: SpecRegistry,
    *,
    code: str,
    facility_id: int,
    period_start: str,
    period_end: str,
    energy_kwh: int,
    processed_kg: int,
    emission_factor_g_per_kwh: int,
    actor: str = "cli",
) -> dict[str, object]:
    """Create and post a carbon entry with computed intensity."""
    period_days(period_start, period_end)
    figures = carbon_figures(
        energy_kwh=energy_kwh,
        processed_kg=processed_kg,
        emission_factor_g_per_kwh=emission_factor_g_per_kwh,
    )
    with store.transaction():
        created = create_record(
            store,
            registry,
            "carbon-entry",
            {
                "code": code,
                "facility_id": facility_id,
                "period_start": period_start,
                "period_end": period_end,
                "energy_kwh": energy_kwh,
                "processed_kg": processed_kg,
                "emission_factor_g_per_kwh": emission_factor_g_per_kwh,
                "co2_grams": figures.co2_grams,
                "intensity_g_per_tonne": figures.intensity_g_per_tonne,
            },
            actor=actor,
        )
        return transition_record(
            store, registry, "carbon-entry", row_int(created, "id"), "posted", actor=actor
        )


def sweep_expired_certificates(
    store: Store, registry: SpecRegistry, *, on_date: str, actor: str = "cli"
) -> dict[str, object]:
    """Expire held certificates whose expiry has passed by ``on_date``."""
    require_date("on_date", on_date)
    held = list_all_records(store, registry, "renewable-certificate", filters={"status": "held"})
    expired = [row for row in held if str(row["expires_on"]) < on_date]
    with store.transaction():
        for row in expired:
            transition_record(
                store, registry, "renewable-certificate", row_int(row, "id"), "expired", actor=actor
            )
    return {
        "on_date": on_date,
        "expired": len(expired),
        "codes": [str(row["code"]) for row in expired],
    }


def replace_meter(
    store: Store,
    registry: SpecRegistry,
    meter_id: int,
    *,
    code: str,
    name: str,
    installed_on: str,
    serial_ref: str = "",
    actor: str = "cli",
) -> dict[str, object]:
    """Retire a meter and install its replacement atomically,
    inheriting facility/utility/modulus/multiplier/contracted kW.
    A duplicate code rolls the retirement back."""
    require_date("installed_on", installed_on)
    meter = get_record(store, registry, "energy-meter", meter_id)
    if str(meter["status"]) == "retired":
        raise ConflictError(f"meter {meter['code']} is already retired")
    with store.transaction():
        transition_record(store, registry, "energy-meter", meter_id, "retired", actor=actor)
        return create_record(
            store,
            registry,
            "energy-meter",
            {
                "code": code,
                "facility_id": row_int(meter, "facility_id"),
                "utility": str(meter["utility"]),
                "name": name,
                "serial_ref": serial_ref,
                "rollover_modulus_kwh": row_int(meter, "rollover_modulus_kwh"),
                "multiplier": row_int(meter, "multiplier"),
                "contracted_kw": row_int(meter, "contracted_kw"),
                "installed_on": installed_on,
            },
            actor=actor,
        )


def consumption_by_utility(store: Store, *, month: str | None = None) -> list[dict[str, object]]:
    """Verified consumption per facility/utility; optional month."""
    require_month(month)
    where = "AND substr(r.read_on, 1, 7) = ?" if month else ""
    params: tuple[object, ...] = (month,) if month else ()
    return store.query(
        "SELECT m.facility_id, m.utility, COUNT(*) AS readings, "
        "SUM(r.consumption_kwh) AS consumption_kwh, "
        "SUM(CASE WHEN r.kind = 'estimated' THEN r.consumption_kwh ELSE 0 END) "
        "AS estimated_kwh "
        "FROM meter_readings r JOIN energy_meters m ON m.id = r.meter_id "
        f"WHERE r.status = 'verified' {where} "
        "GROUP BY m.facility_id, m.utility ORDER BY m.facility_id, m.utility",
        params,
    )


def bill_status_totals(store: Store) -> list[dict[str, object]]:
    """Bill count, billed/expected cents and variance per status."""
    return store.query(
        "SELECT status, COUNT(*) AS bills, SUM(billed_kwh) AS billed_kwh, "
        "SUM(metered_kwh) AS metered_kwh, SUM(billed_cents) AS billed_cents, "
        "SUM(expected_cents) AS expected_cents, "
        "SUM(variance_cents) AS variance_cents "
        "FROM utility_bills GROUP BY status ORDER BY status"
    )


def unpaid_bills(store: Store, *, on_date: str) -> list[dict[str, object]]:
    """Approved bills due on or before ``on_date``, oldest first."""
    require_date("on_date", on_date)
    return store.query(
        "SELECT id AS bill_id, code, meter_id, period_start, period_end, "
        "due_on, billed_cents, expected_cents, variance_bp "
        "FROM utility_bills WHERE status = 'approved' "
        "AND due_on != '' AND due_on <= ? ORDER BY due_on, id",
        (on_date,),
    )


def allocation_by_cost_centre(store: Store) -> list[dict[str, object]]:
    """Posted allocated kWh and cents per cost centre."""
    return store.query(
        "SELECT cost_centre, COUNT(*) AS allocations, "
        "SUM(allocated_kwh) AS allocated_kwh, "
        "SUM(allocated_cents) AS allocated_cents "
        "FROM energy_allocations WHERE status = 'posted' "
        "GROUP BY cost_centre ORDER BY allocated_cents DESC, cost_centre"
    )


def demand_peaks_by_meter(store: Store) -> list[dict[str, object]]:
    """Peak/excess kW and charges per meter; waived/void excluded."""
    return store.query(
        "SELECT d.meter_id, m.code AS meter_code, m.utility, "
        "COUNT(*) AS events, MAX(d.peak_kw) AS peak_kw, "
        "SUM(d.excess_kw) AS excess_kw, SUM(d.charge_cents) AS charge_cents "
        "FROM demand_events d JOIN energy_meters m ON m.id = d.meter_id "
        "WHERE d.status IN ('recorded', 'verified') "
        "GROUP BY d.meter_id ORDER BY peak_kw DESC, d.meter_id"
    )


def certificate_coverage_by_facility(store: Store) -> list[dict[str, object]]:
    """Held/retired certificate kWh; coverage is retired as floored
    bp of verified electricity consumption per facility."""
    rows = store.query(
        "SELECT f.id AS facility_id, f.code AS facility_code, "
        "COALESCE(c.held_kwh, 0) AS held_kwh, "
        "COALESCE(c.retired_kwh, 0) AS retired_kwh, "
        "COALESCE(c.expired, 0) AS expired, "
        "COALESCE(c.cancelled, 0) AS cancelled, "
        "COALESCE(u.consumption_kwh, 0) AS consumption_kwh "
        "FROM facilities f LEFT JOIN ("
        "SELECT facility_id, "
        "SUM(CASE WHEN status = 'held' THEN quantity_kwh - retired_kwh "
        "ELSE 0 END) AS held_kwh, "
        "SUM(retired_kwh) AS retired_kwh, "
        "SUM(CASE WHEN status = 'expired' THEN 1 ELSE 0 END) AS expired, "
        "SUM(CASE WHEN status = 'cancelled' THEN 1 ELSE 0 END) AS cancelled "
        "FROM renewable_certificates GROUP BY facility_id"
        ") c ON c.facility_id = f.id LEFT JOIN ("
        "SELECT m.facility_id, SUM(r.consumption_kwh) AS consumption_kwh "
        "FROM meter_readings r JOIN energy_meters m ON m.id = r.meter_id "
        "WHERE r.status = 'verified' AND m.utility = 'electricity' "
        "GROUP BY m.facility_id"
        ") u ON u.facility_id = f.id "
        "WHERE c.facility_id IS NOT NULL OR u.facility_id IS NOT NULL "
        "ORDER BY f.id"
    )
    return [
        {
            **row,
            "coverage_bp": certificate_coverage_bp(
                row_int(row, "retired_kwh"), row_int(row, "consumption_kwh")
            ),
        }
        for row in rows
    ]


def carbon_by_facility(store: Store) -> list[dict[str, object]]:
    """Posted carbon totals per facility; intensity recomputes
    from summed grams/kg, not an average of period figures."""
    rows = store.query(
        "SELECT facility_id, COUNT(*) AS entries, "
        "SUM(energy_kwh) AS energy_kwh, SUM(processed_kg) AS processed_kg, "
        "SUM(co2_grams) AS co2_grams "
        "FROM carbon_entries WHERE status = 'posted' "
        "GROUP BY facility_id ORDER BY facility_id"
    )
    report: list[dict[str, object]] = []
    for row in rows:
        processed = row_int(row, "processed_kg")
        grams = row_int(row, "co2_grams")
        intensity = div_half_up(grams * 1000, processed) if processed else 0
        report.append(
            {**row, "co2_kg": div_half_up(grams, 1000), "intensity_g_per_tonne": intensity}
        )
    return report


def meter_status_totals(store: Store) -> list[dict[str, object]]:
    """Meter count per utility and lifecycle status."""
    return store.query(
        "SELECT utility, status, COUNT(*) AS meters FROM energy_meters "
        "GROUP BY utility, status ORDER BY utility, status"
    )


def energy_cost_per_tonne(store: Store, *, processed_kg: int) -> dict[str, object]:
    """Paid bill cents per tonne processed, exact half-up."""
    row = store.query_one(
        "SELECT COALESCE(SUM(billed_cents), 0) AS paid_cents, "
        "COALESCE(SUM(metered_kwh), 0) AS metered_kwh "
        "FROM utility_bills WHERE status = 'paid'"
    )
    paid = row_int(row, "paid_cents") if row else 0
    metered = row_int(row, "metered_kwh") if row else 0
    return {
        "paid_cents": paid,
        "metered_kwh": metered,
        "processed_kg": processed_kg,
        "cost_cents_per_tonne": cost_per_tonne_cents(paid, processed_kg),
    }


def evaluate_energy_target(
    store: Store, registry: SpecRegistry, target_id: int, *, actor: str = "cli"
) -> dict[str, object]:
    """Evaluate a draft/active target against verified consumption
    in its period: at/under target is ``met``, above ``missed``."""
    target = get_record(store, registry, "energy-target", target_id)
    if str(target["status"]) not in ("draft", "active"):
        raise ConflictError(f"target {target['code']} is {target['status']}")
    period_days(str(target["period_start"]), str(target["period_end"]))
    row = store.query_one(
        "SELECT COALESCE(SUM(r.consumption_kwh), 0) AS actual_kwh "
        "FROM meter_readings r JOIN energy_meters m ON m.id = r.meter_id "
        "WHERE r.status = 'verified' AND m.facility_id = ? AND m.utility = ? "
        "AND r.read_on >= ? AND r.read_on <= ?",
        (
            row_int(target, "facility_id"),
            str(target["utility"]),
            str(target["period_start"]),
            str(target["period_end"]),
        ),
    )
    actual = row_int(row, "actual_kwh") if row else 0
    target_kwh = row_int(target, "target_kwh")
    variance = actual - target_kwh
    variance_bp = div_half_up(variance * 10_000, target_kwh) if target_kwh else 0
    outcome = "met" if actual <= target_kwh else "missed"
    with store.transaction():
        if str(target["status"]) == "draft":
            transition_record(store, registry, "energy-target", target_id, "active", actor=actor)
        update_record(
            store,
            registry,
            "energy-target",
            target_id,
            {"actual_kwh": actual, "variance_kwh": variance, "variance_bp": variance_bp},
            actor=actor,
        )
        return transition_record(store, registry, "energy-target", target_id, outcome, actor=actor)


def void_bill_allocations(
    store: Store, registry: SpecRegistry, bill_id: int, *, actor: str = "cli"
) -> dict[str, object]:
    """Void a bill's live allocations so it can be re-allocated.

    Paid bills keep their allocations: the money has moved.
    """
    bill = get_record(store, registry, "utility-bill", bill_id)
    if str(bill["status"]) == "paid":
        raise ConflictError(f"bill {bill['code']} is paid; allocations stand")
    live = [
        row
        for row in list_all_records(
            store, registry, "energy-allocation", filters={"bill_id": bill_id}
        )
        if str(row["status"]) != "void"
    ]
    if not live:
        raise ConflictError(f"bill {bill['code']} has no live allocations")
    with store.transaction():
        for row in live:
            transition_record(
                store, registry, "energy-allocation", row_int(row, "id"), "void", actor=actor
            )
    return {"bill_id": bill_id, "voided": len(live), "codes": [str(row["code"]) for row in live]}


def reading_quality_by_meter(store: Store) -> list[dict[str, object]]:
    """Verified readings per meter with estimated share in bp.

    A high estimated share means bills reconcile against guesses;
    the share floors so quality is never overstated.
    """
    rows = store.query(
        "SELECT r.meter_id, m.code AS meter_code, COUNT(*) AS readings, "
        "SUM(r.consumption_kwh) AS consumption_kwh, "
        "SUM(CASE WHEN r.kind = 'estimated' THEN r.consumption_kwh ELSE 0 END) "
        "AS estimated_kwh FROM meter_readings r "
        "JOIN energy_meters m ON m.id = r.meter_id "
        "WHERE r.status = 'verified' GROUP BY r.meter_id ORDER BY r.meter_id"
    )
    return [
        {
            **row,
            "estimated_bp": ratio_bp(
                row_int(row, "estimated_kwh"), row_int(row, "consumption_kwh")
            ),
        }
        for row in rows
    ]


def target_outcomes(store: Store) -> list[dict[str, object]]:
    """Target count and target/actual kWh per lifecycle status."""
    return store.query(
        "SELECT status, COUNT(*) AS targets, SUM(target_kwh) AS target_kwh, "
        "SUM(actual_kwh) AS actual_kwh, SUM(variance_kwh) AS variance_kwh "
        "FROM energy_targets GROUP BY status ORDER BY status"
    )
