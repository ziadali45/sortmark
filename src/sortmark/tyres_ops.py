"""Tyre operations: shredding, crumb lots, shipments, targets.

Each operation checks status and facility inside the same
transaction as its writes and audit rows, so a lot cannot be
shredded twice, recovered product cannot pass the grams that
were shredded, and a crumb price is the source price that was
active when the lot was produced. Pure rules live in
:mod:`sortmark.tyres`.
"""

from __future__ import annotations

from sortmark.errors import ConflictError
from sortmark.money import require_non_negative, require_positive
from sortmark.records import create_record, get_record, require_at_facility, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record, update_record
from sortmark.tyres import (
    crumb_purity_band_bp,
    crumb_value_cents,
    daily_rate_grams,
    effective_crumb_price_cents_per_kg,
    fluff_value_cents,
    margin_bp,
    margin_cents,
    mesh_band,
    mesh_share_bp,
    price_cents_per_tonne,
    recovered_grams,
    shipment_value_cents,
    shred_recovery_bp,
    shred_share_bp,
    shred_waste_bp,
    shred_waste_grams,
    steel_value_cents,
    target_attainment_bp,
    target_shortfall_grams,
    target_standing,
    target_surplus_grams,
    throughput_grams_per_hour,
    value_per_tonne_cents,
)
from sortmark.validation import require_date, require_percent_bp, require_text


def _lot_in_status(
    store: Store,
    registry: SpecRegistry,
    lot_id: int,
    facility_id: int,
    statuses: tuple[str, ...],
) -> dict[str, object]:
    """Fetch a tyre lot at the facility in one of the statuses."""
    lot = get_record(store, registry, "tyre-lot", lot_id)
    require_at_facility(lot, facility_id, "tyre lot")
    if str(lot["status"]) not in statuses:
        raise ConflictError(f"tyre lot {lot['code']} is {lot['status']}")
    return lot


def _stored_product_lot(
    store: Store,
    registry: SpecRegistry,
    entity: str,
    values: dict[str, object],
    actor: str,
) -> dict[str, object]:
    """Create a recovered product lot and store it, same transaction."""
    lot = create_record(store, registry, entity, values, actor=actor)
    return transition_record(store, registry, entity, row_int(lot, "id"), "stored", actor=actor)


def _create_shred_products(
    store: Store,
    registry: SpecRegistry,
    *,
    facility_id: int,
    source: dict[str, object],
    batch_id: int,
    shredded_on: str,
    crumb_code: str,
    steel_code: str,
    fluff_code: str,
    crumb_grams: int,
    steel_grams: int,
    fluff_grams: int,
    mesh_size: int,
    crumb_purity_bp: int,
    steel_purity_bp: int,
    fluff_moisture_bp: int,
    actor: str,
) -> tuple[dict[str, object], dict[str, object], dict[str, object], int, int, int]:
    """Create the stored crumb, steel and fluff lots for a batch.

    Prices come from the lot source, snapshotted on each lot;
    the caller owns the transaction, so the three lots land
    with the batch or not at all.
    """
    crumb_price = row_int(source, "crumb_price_cents_per_kg")
    crumb_total = crumb_value_cents(crumb_grams, crumb_price, mesh_size, crumb_purity_bp)
    crumb_lot = _stored_product_lot(
        store,
        registry,
        "crumb-lot",
        {
            "code": crumb_code,
            "facility_id": facility_id,
            "source_id": row_int(source, "id"),
            "shred_batch_id": batch_id,
            "produced_on": shredded_on,
            "weight_grams": crumb_grams,
            "mesh_size": mesh_size,
            "purity_bp": crumb_purity_bp,
            "price_cents_per_kg": crumb_price,
            "total_cents": crumb_total,
        },
        actor,
    )
    steel_price = row_int(source, "steel_price_cents_per_kg")
    steel_total = steel_value_cents(steel_grams, steel_price, steel_purity_bp)
    steel_lot = _stored_product_lot(
        store,
        registry,
        "steel-wire-lot",
        {
            "code": steel_code,
            "facility_id": facility_id,
            "shred_batch_id": batch_id,
            "produced_on": shredded_on,
            "weight_grams": steel_grams,
            "purity_bp": steel_purity_bp,
            "price_cents_per_kg": steel_price,
            "total_cents": steel_total,
        },
        actor,
    )
    fluff_price = row_int(source, "fluff_price_cents_per_kg")
    fluff_total = fluff_value_cents(fluff_grams, fluff_price, fluff_moisture_bp)
    fluff_lot = _stored_product_lot(
        store,
        registry,
        "textile-fluff-lot",
        {
            "code": fluff_code,
            "facility_id": facility_id,
            "shred_batch_id": batch_id,
            "produced_on": shredded_on,
            "weight_grams": fluff_grams,
            "moisture_bp": fluff_moisture_bp,
            "price_cents_per_kg": fluff_price,
            "total_cents": fluff_total,
        },
        actor,
    )
    return crumb_lot, steel_lot, fluff_lot, crumb_total, steel_total, fluff_total


def shred_tyre_lot(
    store: Store,
    registry: SpecRegistry,
    *,
    code: str,
    crumb_code: str,
    steel_code: str,
    fluff_code: str,
    facility_id: int,
    tyre_lot_id: int,
    shredded_on: str,
    input_grams: int,
    crumb_grams: int,
    steel_grams: int,
    fluff_grams: int,
    minutes: int,
    mesh_size: int,
    crumb_purity_bp: int,
    steel_purity_bp: int,
    fluff_moisture_bp: int,
    actor: str = "cli",
) -> dict[str, object]:
    """Shred a graded lot into crumb, steel and fluff lots.

    Input cannot pass the lot usable grams, the three outputs
    cannot pass the input, and crumb purity below the source
    floor is refused. The batch, the three stored product
    lots and the lot move to shredded land in one transaction.
    """
    require_date("shredded_on", shredded_on)
    require_positive("input_grams", input_grams)
    require_positive("crumb_grams", crumb_grams)
    require_positive("steel_grams", steel_grams)
    require_positive("fluff_grams", fluff_grams)
    require_positive("minutes", minutes)
    require_non_negative("mesh_size", mesh_size)
    require_percent_bp("crumb_purity_bp", crumb_purity_bp)
    require_percent_bp("steel_purity_bp", steel_purity_bp)
    require_percent_bp("fluff_moisture_bp", fluff_moisture_bp)
    waste = shred_waste_grams(input_grams, crumb_grams, steel_grams, fluff_grams)
    throughput = throughput_grams_per_hour(input_grams, minutes)
    with store.transaction():
        lot = _lot_in_status(store, registry, tyre_lot_id, facility_id, ("graded",))
        if input_grams > row_int(lot, "usable_grams"):
            raise ConflictError(
                f"tyre lot {lot['code']} has {row_int(lot, 'usable_grams')} usable "
                f"grams, cannot shred {input_grams}"
            )
        source = get_record(store, registry, "tyre-source", row_int(lot, "source_id"))
        if crumb_purity_bp < row_int(source, "min_crumb_purity_bp"):
            raise ConflictError(
                f"tyre source {source['code']} needs "
                f"{row_int(source, 'min_crumb_purity_bp')} bp crumb purity, "
                f"got {crumb_purity_bp}"
            )
        batch = create_record(
            store,
            registry,
            "shred-batch",
            {
                "code": code,
                "facility_id": facility_id,
                "tyre_lot_id": tyre_lot_id,
                "shredded_on": shredded_on,
                "input_grams": input_grams,
                "crumb_grams": crumb_grams,
                "steel_grams": steel_grams,
                "fluff_grams": fluff_grams,
                "waste_grams": waste,
                "crumb_share_bp": shred_share_bp(input_grams, crumb_grams),
                "steel_share_bp": shred_share_bp(input_grams, steel_grams),
                "fluff_share_bp": shred_share_bp(input_grams, fluff_grams),
                "minutes": minutes,
                "throughput_grams_per_hour": throughput,
            },
            actor=actor,
        )
        products = _create_shred_products(
            store,
            registry,
            facility_id=facility_id,
            source=source,
            batch_id=row_int(batch, "id"),
            shredded_on=shredded_on,
            crumb_code=crumb_code,
            steel_code=steel_code,
            fluff_code=fluff_code,
            crumb_grams=crumb_grams,
            steel_grams=steel_grams,
            fluff_grams=fluff_grams,
            mesh_size=mesh_size,
            crumb_purity_bp=crumb_purity_bp,
            steel_purity_bp=steel_purity_bp,
            fluff_moisture_bp=fluff_moisture_bp,
            actor=actor,
        )
        crumb_lot, steel_lot, fluff_lot, crumb_total, steel_total, fluff_total = products
        lot = transition_record(store, registry, "tyre-lot", tyre_lot_id, "shredded", actor=actor)
    return {
        "batch": batch,
        "lot": lot,
        "crumb_lot": crumb_lot,
        "steel_lot": steel_lot,
        "fluff_lot": fluff_lot,
        "waste_grams": waste,
        "recovered_grams": recovered_grams(crumb_grams, steel_grams, fluff_grams),
        "crumb_share_bp": shred_share_bp(input_grams, crumb_grams),
        "steel_share_bp": shred_share_bp(input_grams, steel_grams),
        "fluff_share_bp": shred_share_bp(input_grams, fluff_grams),
        "recovery_bp": shred_recovery_bp(input_grams, crumb_grams, steel_grams, fluff_grams),
        "waste_bp": shred_waste_bp(input_grams, crumb_grams, steel_grams, fluff_grams),
        "throughput_grams_per_hour": throughput,
        "mesh_band": mesh_band(mesh_size),
        "crumb_total_cents": crumb_total,
        "steel_total_cents": steel_total,
        "fluff_total_cents": fluff_total,
        "recovered_value_cents": crumb_total + steel_total + fluff_total,
    }


def produce_crumb_lot(
    store: Store,
    registry: SpecRegistry,
    *,
    code: str,
    facility_id: int,
    source_id: int,
    produced_on: str,
    weight_grams: int,
    mesh_size: int,
    purity_bp: int,
    shred_batch_id: int | None = None,
    actor: str = "cli",
) -> dict[str, object]:
    """Produce a crumb lot priced by an active tyre source.

    Purity below the source minimum is refused rather than
    discounted into a grade the crumb does not meet; at or
    above it, mesh and purity shares price the lot and the
    snapshot price and total are stored on it. A named shred
    batch must be live at the same facility, and the lot is
    stored ready for shipment.
    """
    require_date("produced_on", produced_on)
    require_positive("weight_grams", weight_grams)
    require_non_negative("mesh_size", mesh_size)
    require_percent_bp("purity_bp", purity_bp)
    with store.transaction():
        source = get_record(store, registry, "tyre-source", source_id)
        if str(source["status"]) != "active":
            raise ConflictError(f"tyre source {source['code']} is {source['status']}")
        if purity_bp < row_int(source, "min_crumb_purity_bp"):
            raise ConflictError(
                f"tyre source {source['code']} needs "
                f"{row_int(source, 'min_crumb_purity_bp')} bp purity, got {purity_bp}"
            )
        if shred_batch_id is not None:
            batch = get_record(store, registry, "shred-batch", shred_batch_id)
            require_at_facility(batch, facility_id, "shred batch")
            if str(batch["status"]) == "void":
                raise ConflictError(f"shred batch {batch['code']} is void")
            if weight_grams > row_int(batch, "crumb_grams"):
                raise ConflictError(
                    f"shred batch {batch['code']} made {row_int(batch, 'crumb_grams')} "
                    f"crumb grams, cannot lot {weight_grams}"
                )
        price = row_int(source, "crumb_price_cents_per_kg")
        total = crumb_value_cents(weight_grams, price, mesh_size, purity_bp)
        values: dict[str, object] = {
            "code": code,
            "facility_id": facility_id,
            "source_id": source_id,
            "produced_on": produced_on,
            "weight_grams": weight_grams,
            "mesh_size": mesh_size,
            "purity_bp": purity_bp,
            "price_cents_per_kg": price,
            "total_cents": total,
        }
        if shred_batch_id is not None:
            values["shred_batch_id"] = shred_batch_id
        lot = _stored_product_lot(store, registry, "crumb-lot", values, actor)
    return {
        "lot": lot,
        "price_cents_per_kg": price,
        "mesh_band": mesh_band(mesh_size),
        "mesh_share_bp": mesh_share_bp(mesh_size),
        "purity_band_bp": crumb_purity_band_bp(purity_bp),
        "effective_price_cents_per_kg": effective_crumb_price_cents_per_kg(
            price, mesh_size, purity_bp
        ),
        "total_cents": total,
        "value_per_tonne_cents": value_per_tonne_cents(total, weight_grams),
    }


def plan_rubber_shipment(
    store: Store,
    registry: SpecRegistry,
    *,
    code: str,
    facility_id: int,
    planned_on: str,
    weight_grams: int,
    price_cents_per_kg: int,
    product_kind: str = "crumb",
    crumb_lot_id: int | None = None,
    party_id: int | None = None,
    actor: str = "cli",
) -> dict[str, object]:
    """Plan a shipment, optionally against a stored crumb lot.

    Weight cannot pass the lot it ships from, the agreed
    price is fixed at planning, and the margin against the
    lot value is reported so a shipment planned below the
    lot valuation is visible before it loads.
    """
    require_date("planned_on", planned_on)
    require_positive("weight_grams", weight_grams)
    require_non_negative("price_cents_per_kg", price_cents_per_kg)
    total = shipment_value_cents(weight_grams, price_cents_per_kg)
    with store.transaction():
        lot_total = 0
        if crumb_lot_id is not None:
            lot = get_record(store, registry, "crumb-lot", crumb_lot_id)
            require_at_facility(lot, facility_id, "crumb lot")
            if str(lot["status"]) != "stored":
                raise ConflictError(f"crumb lot {lot['code']} is {lot['status']}")
            if weight_grams > row_int(lot, "weight_grams"):
                raise ConflictError(
                    f"crumb lot {lot['code']} holds {row_int(lot, 'weight_grams')} "
                    f"grams, cannot ship {weight_grams}"
                )
            lot_total = row_int(lot, "total_cents")
        values: dict[str, object] = {
            "code": code,
            "facility_id": facility_id,
            "product_kind": product_kind,
            "planned_on": planned_on,
            "weight_grams": weight_grams,
            "price_cents_per_kg": price_cents_per_kg,
            "total_cents": total,
        }
        if crumb_lot_id is not None:
            values["crumb_lot_id"] = crumb_lot_id
        if party_id is not None:
            values["party_id"] = party_id
        shipment = create_record(store, registry, "rubber-shipment", values, actor=actor)
    return {
        "shipment": shipment,
        "weight_grams": weight_grams,
        "price_cents_per_kg": price_cents_per_kg,
        "price_cents_per_tonne": price_cents_per_tonne(price_cents_per_kg),
        "total_cents": total,
        "margin_cents": margin_cents(total, lot_total),
        "margin_bp": margin_bp(total, lot_total),
    }


def dispatch_rubber_shipment(
    store: Store,
    registry: SpecRegistry,
    shipment_id: int,
    *,
    actor: str = "cli",
) -> dict[str, object]:
    """Dispatch a planned shipment and ship its crumb lot.

    A planned shipment passes through loaded to dispatched
    in one transaction with its crumb lot moving to shipped,
    so a dispatched shipment always shows the lot that left
    with it and a lot ships exactly once.
    """
    with store.transaction():
        shipment = get_record(store, registry, "rubber-shipment", shipment_id)
        if str(shipment["status"]) not in ("planned", "loaded"):
            raise ConflictError(f"rubber shipment {shipment['code']} is {shipment['status']}")
        lot_id = shipment.get("crumb_lot_id")
        lot: dict[str, object] | None = None
        if isinstance(lot_id, int):
            lot = get_record(store, registry, "crumb-lot", lot_id)
            if str(lot["status"]) != "stored":
                raise ConflictError(f"crumb lot {lot['code']} is {lot['status']}")
        if str(shipment["status"]) == "planned":
            transition_record(
                store, registry, "rubber-shipment", shipment_id, "loaded", actor=actor
            )
        shipment = transition_record(
            store, registry, "rubber-shipment", shipment_id, "dispatched", actor=actor
        )
        if lot is not None and isinstance(lot_id, int):
            lot = transition_record(store, registry, "crumb-lot", lot_id, "shipped", actor=actor)
    return {
        "shipment": shipment,
        "lot": lot,
        "weight_grams": row_int(shipment, "weight_grams"),
        "total_cents": row_int(shipment, "total_cents"),
    }


def set_tyre_target(
    store: Store,
    registry: SpecRegistry,
    *,
    code: str,
    facility_id: int,
    label: str,
    period_start: str,
    period_days: int,
    target_grams: int,
    actor: str = "cli",
) -> dict[str, object]:
    """Set a usable-grams recovery target for a period.

    The daily rate the target implies is reported with it,
    so a period goal is set against the intake rhythm the
    sources actually deliver.
    """
    require_date("period_start", period_start)
    require_text("label", label)
    require_positive("period_days", period_days)
    require_positive("target_grams", target_grams)
    with store.transaction():
        target = create_record(
            store,
            registry,
            "tyre-target",
            {
                "code": code,
                "facility_id": facility_id,
                "label": label,
                "period_start": period_start,
                "period_days": period_days,
                "target_grams": target_grams,
                "achieved_grams": 0,
                "attainment_bp": 0,
            },
            actor=actor,
        )
    return {
        "target": target,
        "target_grams": target_grams,
        "daily_rate_grams": daily_rate_grams(target_grams, period_days),
    }


def assess_tyre_target(
    store: Store,
    registry: SpecRegistry,
    target_id: int,
    *,
    actor: str = "cli",
) -> dict[str, object]:
    """Close a target met or missed on usable grams received.

    Achieved grams are summed in SQL from non-rejected tyre
    lots received at the facility inside the target period,
    inside the same transaction as the update and the move
    to met or missed, so the verdict and its grams agree.
    """
    with store.transaction():
        target = get_record(store, registry, "tyre-target", target_id)
        if str(target["status"]) != "active":
            raise ConflictError(f"tyre target {target['code']} is {target['status']}")
        row = store.query_one(
            "SELECT COALESCE(SUM(usable_grams), 0) AS achieved_grams, "
            "COUNT(*) AS lots FROM tyre_lots "
            "WHERE facility_id = ? AND status != 'rejected' "
            "AND received_on >= ? "
            "AND received_on < date(?, '+' || ? || ' days')",
            (
                row_int(target, "facility_id"),
                str(target["period_start"]),
                str(target["period_start"]),
                row_int(target, "period_days"),
            ),
        )
        achieved = row_int(row, "achieved_grams") if row else 0
        lots = row_int(row, "lots") if row else 0
        target_grams = row_int(target, "target_grams")
        attainment = target_attainment_bp(achieved, target_grams)
        update_record(
            store,
            registry,
            "tyre-target",
            target_id,
            {"achieved_grams": achieved, "attainment_bp": attainment},
            actor=actor,
        )
        outcome = "met" if achieved >= target_grams else "missed"
        closed = transition_record(store, registry, "tyre-target", target_id, outcome, actor=actor)
    return {
        "target": closed,
        "outcome": outcome,
        "lots": lots,
        "achieved_grams": achieved,
        "target_grams": target_grams,
        "attainment_bp": attainment,
        "shortfall_grams": target_shortfall_grams(achieved, target_grams),
        "surplus_grams": target_surplus_grams(achieved, target_grams),
        "standing": target_standing(achieved, target_grams),
    }
