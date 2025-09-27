"""Quality certificates for the output quality lab.

Split from :mod:`sortmark.lab_claims`, which re-exports
these names. A certificate summarises the verified results
behind one shipment; creation and the move to issued are
one transaction.
"""

from __future__ import annotations

from sortmark.errors import ConflictError, ValidationError
from sortmark.records import create_record, get_record, list_all_records, row_int
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record
from sortmark.validation import require_date


def shipment_results(
    store: Store, registry: SpecRegistry, shipment_id: int, *, verified_only: bool = True
) -> list[dict[str, object]]:
    """Results behind a shipment, through its samples, in id order."""
    get_record(store, registry, "shipment", shipment_id)
    status_clause = "AND r.status = 'verified'" if verified_only else "AND r.status != 'void'"
    return store.query(
        "SELECT r.* FROM test_results r "
        "JOIN lab_samples s ON s.id = r.sample_id "
        f"WHERE s.shipment_id = ? {status_clause} ORDER BY r.id",
        (shipment_id,),
    )


def certificate_blockers(results: list[dict[str, object]]) -> tuple[str, ...]:
    """Reasons verified results cannot support a certificate."""
    if not results:
        return ("no verified test results for this shipment",)
    blockers: list[str] = []
    for result in results:
        if result["verdict"] == "fail":
            blockers.append(
                f"result {result['code']} failed {result['parameter']} "
                f"by {result['deviation_value']} {result['unit']}"
            )
    return tuple(blockers)


def issue_certificate(
    store: Store,
    registry: SpecRegistry,
    *,
    code: str,
    shipment_id: int,
    issued_on: str,
    expires_on: str = "",
    actor: str = "cli",
) -> dict[str, object]:
    """Issue a quality certificate gated on passing verified results.

    At least one verified result must stand behind the shipment and
    none may have failed; marginal results are counted and shown,
    not hidden. Counts and the worst deviation are snapshotted,
    and creation plus the move to issued are one transaction.
    """
    shipment = get_record(store, registry, "shipment", shipment_id)
    if shipment["status"] == "cancelled":
        raise ConflictError(f"shipment {shipment['code']} is cancelled")
    require_date("issued_on", issued_on)
    if expires_on:
        require_date("expires_on", expires_on)
        if expires_on < issued_on:
            raise ValidationError("expires_on is before issued_on")
    results = shipment_results(store, registry, shipment_id)
    blockers = certificate_blockers(results)
    if blockers:
        raise ConflictError("; ".join(blockers))
    samples = list_all_records(store, registry, "lab-sample", filters={"shipment_id": shipment_id})
    with store.transaction():
        certificate = create_record(
            store,
            registry,
            "quality-certificate",
            {
                "code": code,
                "shipment_id": shipment_id,
                "facility_id": row_int(shipment, "facility_id"),
                "material_id": row_int(shipment, "material_id"),
                "party_id": row_int(shipment, "party_id"),
                "sample_id": row_int(samples[0], "id") if samples else None,
                "issued_on": issued_on,
                "expires_on": expires_on,
                "result_count": len(results),
                "pass_count": sum(1 for r in results if r["verdict"] == "pass"),
                "marginal_count": sum(1 for r in results if r["verdict"] == "marginal"),
                "fail_count": 0,
                "worst_deviation_bp": max(row_int(r, "deviation_bp") for r in results),
            },
            actor=actor,
        )
        return transition_record(
            store,
            registry,
            "quality-certificate",
            row_int(certificate, "id"),
            "issued",
            actor=actor,
        )


def revoke_certificate(
    store: Store, registry: SpecRegistry, certificate_id: int, *, actor: str = "cli"
) -> dict[str, object]:
    """Revoke a draft or issued certificate."""
    return transition_record(
        store, registry, "quality-certificate", certificate_id, "revoked", actor=actor
    )
