"""Stock balance, line-run yield and contract checks."""

from __future__ import annotations

from sortmark.errors import ValidationError
from sortmark.money import ratio_bp
from sortmark.records import get_record, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store


def stock_balance_kg(store: Store, facility_id: int, material_id: int) -> int:
    """Signed sum of movements; inbound/baled add, shipped/residue subtract
    is encoded by the sign of ``kg`` chosen at record time, so this is a
    plain sum kept exact in SQL."""
    value = store.scalar(
        "SELECT COALESCE(SUM(kg), 0) FROM stock_movements "
        "WHERE facility_id = ? AND material_id = ?",
        (facility_id, material_id),
    )
    return int(str(value))


def run_yield_bp(input_kg: int, output_kg: int) -> int:
    if input_kg <= 0:
        return 0
    if output_kg > input_kg:
        raise ValidationError("output_kg cannot exceed input_kg")
    return ratio_bp(output_kg, input_kg)


def run_summary(store: Store, registry: SpecRegistry, run_id: int) -> dict[str, object]:
    run = get_record(store, registry, "run", run_id)
    input_kg = row_int(run, "input_kg")
    output_kg = row_int(run, "output_kg")
    residue_kg = row_int(run, "residue_kg")
    return {
        "run": run["code"],
        "input_kg": input_kg,
        "output_kg": output_kg,
        "residue_kg": residue_kg,
        "unaccounted_kg": input_kg - output_kg - residue_kg,
        "yield_bp": run_yield_bp(input_kg, output_kg),
        "downtime_minutes": row_int(run, "downtime_minutes"),
    }


def contract_active_on(contract: dict[str, object], on_date: str) -> bool:
    return contract["status"] == "active" and str(contract["starts_on"]) <= on_date <= str(
        contract["ends_on"]
    )
