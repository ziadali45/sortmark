"""Residual monitoring: leachate samples and gas flare readings."""

from __future__ import annotations

from sortmark.errors import ConflictError
from sortmark.money import require_non_negative
from sortmark.records import create_record, get_record, require_at_facility
from sortmark.residual_rules import flare_verdict, leachate_verdict
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record
from sortmark.validation import require_date


def record_leachate_sample(
    store: Store,
    registry: SpecRegistry,
    *,
    code: str,
    facility_id: int,
    cell_id: int,
    sampled_on: str,
    sampler: str,
    ph_x10: int,
    ammonia_mg_l_x10: int,
    cod_mg_l: int,
    actor: str = "cli",
) -> dict[str, object]:
    """Record a leachate sample, capping a cell that fails.

    A failing sample means the cell leachate is past discharge
    limits, so a cell still taking waste moves to capping in the
    same transaction; no further loads are accepted into it
    until the failure is dealt with outside this record.
    """
    require_date("sampled_on", sampled_on)
    verdict = leachate_verdict(ph_x10, ammonia_mg_l_x10, cod_mg_l)
    with store.transaction():
        cell = get_record(store, registry, "landfill-cell", cell_id)
        require_at_facility(cell, facility_id, "cell")
        sample = create_record(
            store,
            registry,
            "leachate-sample",
            {
                "code": code,
                "facility_id": facility_id,
                "cell_id": cell_id,
                "sampled_on": sampled_on,
                "sampler": sampler,
                "ph_x10": ph_x10,
                "ammonia_mg_l_x10": ammonia_mg_l_x10,
                "cod_mg_l": cod_mg_l,
            },
            actor=actor,
        )
        cell_status = str(cell["status"])
        if verdict == "fail" and cell_status in ("open", "filling"):
            cell = transition_record(
                store, registry, "landfill-cell", cell_id, "capping", actor=actor
            )
            cell_status = str(cell["status"])
    return {"sample": sample, "verdict": verdict, "cell_status": cell_status}


def record_gas_flare_reading(
    store: Store,
    registry: SpecRegistry,
    *,
    code: str,
    facility_id: int,
    cell_id: int,
    read_on: str,
    operator: str,
    methane_bp: int,
    flow_m3_per_hour: int,
    flare_temp_c: int,
    uptime_minutes: int,
    actor: str = "cli",
) -> dict[str, object]:
    """Record a landfill gas flare reading with its verdict.

    The cell must belong to the facility; a closed cell has no
    flare to read. The verdict is computed from the reading and
    returned, never stored, so limits can be restated without
    rewriting history.
    """
    require_date("read_on", read_on)
    require_non_negative("flow_m3_per_hour", flow_m3_per_hour)
    verdict = flare_verdict(methane_bp, flare_temp_c, uptime_minutes)
    with store.transaction():
        cell = get_record(store, registry, "landfill-cell", cell_id)
        require_at_facility(cell, facility_id, "cell")
        if str(cell["status"]) == "closed":
            raise ConflictError(f"cell {cell['code']} is closed")
        reading = create_record(
            store,
            registry,
            "gas-flare-reading",
            {
                "code": code,
                "facility_id": facility_id,
                "cell_id": cell_id,
                "read_on": read_on,
                "operator": operator,
                "methane_bp": methane_bp,
                "flow_m3_per_hour": flow_m3_per_hour,
                "flare_temp_c": flare_temp_c,
                "uptime_minutes": uptime_minutes,
            },
            actor=actor,
        )
    return {"reading": reading, "verdict": verdict}
