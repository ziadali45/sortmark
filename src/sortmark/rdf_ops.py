"""RDF operations: gate, shred, bales, lots, tests, targets.

Checks and writes share one transaction so feedstock cannot
be processed before acceptance and a batch cannot yield
more than went in. Figures come from :mod:`sortmark.rdf`.
"""

from __future__ import annotations

from sortmark.errors import ConflictError, ValidationError
from sortmark.money import require_non_negative, require_positive
from sortmark.rdf import (
    batch_loss_grams,
    dry_grams,
    expected_rdf_grams,
    feedstock_value_cents,
    feedstock_verdict,
    rdf_yield_bp,
    yield_verdict,
)
from sortmark.records import create_record, get_record, require_at_facility, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record, update_record
from sortmark.validation import require_choice, require_date


def accept_rdf_feedstock(
    store: Store, registry: SpecRegistry, feedstock_id: int, *, actor: str = "cli"
) -> dict[str, object]:
    """Gate a received feedstock load and value its expected RDF.

    The verdict comes from its chlorine, moisture and inert
    shares; expectation, total and status land together.
    """
    with store.transaction():
        feedstock = get_record(store, registry, "rdf-feedstock", feedstock_id)
        if str(feedstock["status"]) not in ("received", "quarantined"):
            raise ConflictError(f"rdf feedstock {feedstock['code']} is {feedstock['status']}")
        chlorine = row_int(feedstock, "chlorine_bp")
        moisture = row_int(feedstock, "moisture_bp")
        inert = row_int(feedstock, "inert_bp")
        verdict = feedstock_verdict(chlorine, moisture, inert)
        category = str(feedstock["category"])
        gross = row_int(feedstock, "gross_grams")
        expected = expected_rdf_grams(gross, category)
        total = feedstock_value_cents(gross, category)
        update_record(
            store,
            registry,
            "rdf-feedstock",
            feedstock_id,
            {"expected_rdf_grams": expected, "total_cents": total},
            actor=actor,
        )
        target = {"accept": "accepted", "quarantine": "quarantined", "reject": "rejected"}[
            verdict
        ]
        if target == str(feedstock["status"]):
            updated = get_record(store, registry, "rdf-feedstock", feedstock_id)
        else:
            updated = transition_record(
                store, registry, "rdf-feedstock", feedstock_id, target, actor=actor
            )
    return {
        "feedstock": updated,
        "verdict": verdict,
        "expected_rdf_grams": expected,
        "total_cents": total,
        "dry_grams": dry_grams(gross, moisture),
    }


def complete_rdf_batch(
    store: Store,
    registry: SpecRegistry,
    batch_id: int,
    *,
    rdf_grams: int,
    aggregate_grams: int = 0,
    fines_grams: int = 0,
    reject_grams: int = 0,
    actor: str = "cli",
) -> dict[str, object]:
    """Complete an RDF batch with its screened outputs.

    Outputs together may not exceed input; the rest is loss.
    An accepted feedstock is marked processed in the same write.
    """
    require_non_negative("rdf_grams", rdf_grams)
    require_non_negative("aggregate_grams", aggregate_grams)
    require_non_negative("fines_grams", fines_grams)
    require_non_negative("reject_grams", reject_grams)
    with store.transaction():
        batch = get_record(store, registry, "rdf-batch", batch_id)
        if str(batch["status"]) not in ("planned", "in_progress"):
            raise ConflictError(f"rdf batch {batch['code']} is {batch['status']}")
        input_grams = row_int(batch, "input_grams")
        require_positive("input_grams", input_grams)
        loss = batch_loss_grams(input_grams, rdf_grams, aggregate_grams, fines_grams, reject_grams)
        category = "mixed"
        feedstock_id = batch["rdf_feedstock_id"]
        if feedstock_id is not None:
            feedstock = get_record(store, registry, "rdf-feedstock", int(str(feedstock_id)))
            require_at_facility(feedstock, row_int(batch, "facility_id"), "rdf feedstock")
            if str(feedstock["status"]) not in ("accepted", "processed"):
                raise ConflictError(f"rdf feedstock {feedstock['code']} is {feedstock['status']}")
            if input_grams > row_int(feedstock, "gross_grams"):
                raise ValidationError("input_grams exceeds the feedstock gross_grams")
            category = str(feedstock["category"])
        update_record(
            store,
            registry,
            "rdf-batch",
            batch_id,
            {
                "rdf_grams": rdf_grams,
                "aggregate_grams": aggregate_grams,
                "fines_grams": fines_grams,
                "reject_grams": reject_grams,
            },
            actor=actor,
        )
        updated = transition_record(
            store, registry, "rdf-batch", batch_id, "completed", actor=actor
        )
        if feedstock_id is not None and str(feedstock["status"]) == "accepted":
            transition_record(
                store, registry, "rdf-feedstock", int(str(feedstock_id)), "processed", actor=actor
            )
    yield_bp = rdf_yield_bp(rdf_grams, input_grams)
    return {
        "batch": updated,
        "yield_bp": yield_bp,
        "yield_verdict": yield_verdict(yield_bp, category),
        "category": category,
        "loss_grams": loss,
    }
