"""Glass furnace feed: bunker drawdown into a batch."""

from __future__ import annotations

from sortmark.errors import ConflictError
from sortmark.glass import (
    batch_total_kg,
    grade_accepts_colour,
    require_bp,
    stock_after_kg,
    virgin_displaced_kg,
)
from sortmark.money import require_positive
from sortmark.records import create_record, get_record, require_at_facility, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import update_record
from sortmark.validation import require_date

check_facility = require_at_facility


def feed_furnace_batch(
    store: Store,
    registry: SpecRegistry,
    *,
    code: str,
    facility_id: int,
    bunker_id: int,
    fed_on: str,
    grade: str,
    net_kg: int,
    cullet_share_bp: int = 10000,
    actor: str = "cli",
) -> dict[str, object]:
    """Feed a bunker drawdown into a furnace batch.

    The grade must accept the bunker colour and the bunker must
    hold the weight: stock never goes negative, checked inside
    the transaction that draws it down. Virgin batch displaced
    is reported from the cullet share of the recipe.
    """
    require_date("fed_on", fed_on)
    require_positive("net_kg", net_kg)
    require_bp("cullet_share_bp", cullet_share_bp)
    batch_kg = batch_total_kg(net_kg, cullet_share_bp)
    with store.transaction():
        bunker = get_record(store, registry, "cullet-bunker", bunker_id)
        check_facility(bunker, facility_id, "bunker")
        if str(bunker["status"]) != "open":
            raise ConflictError(f"bunker {bunker['code']} is {bunker['status']}")
        if not grade_accepts_colour(grade, str(bunker["colour"])):
            raise ConflictError(
                f"grade {grade} cannot draw {bunker['colour']} cullet from bunker {bunker['code']}"
            )
        stock = row_int(bunker, "stock_kg")
        if net_kg > stock:
            raise ConflictError(f"bunker {bunker['code']} holds {stock} kg, cannot feed {net_kg}")
        batch = create_record(
            store,
            registry,
            "furnace-feed-batch",
            {
                "code": code,
                "facility_id": facility_id,
                "bunker_id": bunker_id,
                "fed_on": fed_on,
                "grade": grade,
                "net_kg": net_kg,
                "cullet_share_bp": cullet_share_bp,
            },
            actor=actor,
        )
        bunker = update_record(
            store,
            registry,
            "cullet-bunker",
            bunker_id,
            {"stock_kg": stock_after_kg(stock, 0, net_kg)},
            actor=actor,
        )
    return {
        "batch": batch,
        "bunker": bunker,
        "batch_total_kg": batch_kg,
        "virgin_displaced_kg": virgin_displaced_kg(net_kg, cullet_share_bp),
    }
