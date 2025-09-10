"""Energy targets and allocation voiding."""

from __future__ import annotations

from sortmark.energy import period_days
from sortmark.errors import ConflictError
from sortmark.money import div_half_up
from sortmark.records import get_record, list_all_records, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record, update_record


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
