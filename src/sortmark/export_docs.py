"""Export and domestic document checklists for shipments.

Every shipment must clear a checklist before dispatch: domestic
loads need a waste transfer note and packing list, export loads
need the full customs set. A required type clears only when a
document of that type is verified (and unexpired on the dispatch
date) or explicitly waived; anything else stays outstanding by
name so the gate can say exactly what is missing.
"""

from __future__ import annotations

from dataclasses import dataclass

from sortmark.errors import ConflictError, ValidationError
from sortmark.records import create_record, get_record, list_records
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record, update_record
from sortmark.validation import require_date

DOMESTIC_DOC_TYPES = ("waste_transfer_note", "packing_list")
EXPORT_DOC_TYPES_REQUIRED = (
    "customs_declaration",
    "bill_of_lading",
    "packing_list",
    "certificate_of_origin",
    "waste_transfer_note",
    "commercial_invoice",
)
OPTIONAL_DOC_TYPES = ("insurance_certificate", "phytosanitary_certificate")


def required_doc_types(export_flag: str) -> tuple[str, ...]:
    """Document types a shipment must clear before dispatch."""
    if export_flag == "export":
        return EXPORT_DOC_TYPES_REQUIRED
    if export_flag == "domestic":
        return DOMESTIC_DOC_TYPES
    raise ValidationError(f"export_flag must be domestic or export, not {export_flag}")


@dataclass(frozen=True)
class ChecklistStatus:
    """Completeness of one shipment's document checklist."""

    required: int
    cleared: int
    outstanding: tuple[str, ...]
    complete: bool


def checklist_status(
    documents: list[dict[str, object]], *, export_flag: str, on_date: str
) -> ChecklistStatus:
    """Judge a checklist against the required types for its flag.

    A required type clears only when a document of that type is
    verified (and unexpired on ``on_date``) or explicitly waived.
    Pending, prepared, rejected and expired documents, and types
    with no document at all, stay outstanding by name so the gate
    can say exactly what is missing.
    """
    require_date("on_date", on_date)
    required = required_doc_types(export_flag)
    cleared_types: set[str] = set()
    for document in documents:
        if document["requirement"] != "required":
            continue
        doc_type = str(document["doc_type"])
        if document["status"] == "waived":
            cleared_types.add(doc_type)
        elif document["status"] == "verified":
            expires = str(document["expires_on"])
            if not expires or expires >= on_date:
                cleared_types.add(doc_type)
    outstanding = tuple(doc_type for doc_type in required if doc_type not in cleared_types)
    return ChecklistStatus(
        required=len(required),
        cleared=len(required) - len(outstanding),
        outstanding=outstanding,
        complete=not outstanding,
    )


def document_blockers(
    documents: list[dict[str, object]], *, export_flag: str, on_date: str
) -> tuple[str, ...]:
    """Human-readable dispatch blockers from an incomplete checklist."""
    status = checklist_status(documents, export_flag=export_flag, on_date=on_date)
    return tuple(f"export document {doc_type} is not verified" for doc_type in status.outstanding)


def shipment_documents(
    store: Store, registry: SpecRegistry, shipment_id: int
) -> list[dict[str, object]]:
    """Every checklist document recorded against a shipment."""
    return list_records(
        store, registry, "export-document", filters={"shipment_id": shipment_id}, limit=10000
    )


def create_export_checklist(
    store: Store,
    registry: SpecRegistry,
    shipment_id: int,
    *,
    code_prefix: str,
    export_flag: str,
    booking_id: int | None = None,
    include_optional: bool = False,
    actor: str = "cli",
) -> list[dict[str, object]]:
    """Create the required checklist for a shipment in one transaction.

    Types already on the checklist are skipped, so re-running after
    adding a booking tops the list up instead of duplicating it.
    Optional types are added only when asked for, marked optional
    so they never block dispatch.
    """
    get_record(store, registry, "shipment", shipment_id)
    required = required_doc_types(export_flag)
    existing = {str(row["doc_type"]) for row in shipment_documents(store, registry, shipment_id)}
    wanted = [(doc_type, "required") for doc_type in required]
    if include_optional:
        wanted.extend((doc_type, "optional") for doc_type in OPTIONAL_DOC_TYPES)
    created: list[dict[str, object]] = []
    with store.transaction():
        for doc_type, requirement in wanted:
            if doc_type in existing:
                continue
            values: dict[str, object] = {
                "code": f"{code_prefix}-{doc_type.upper()}",
                "shipment_id": shipment_id,
                "doc_type": doc_type,
                "requirement": requirement,
            }
            if booking_id is not None:
                values["booking_id"] = booking_id
            created.append(create_record(store, registry, "export-document", values, actor=actor))
    return created


def prepare_document(
    store: Store,
    registry: SpecRegistry,
    document_id: int,
    *,
    reference: str,
    issued_on: str,
    expires_on: str = "",
    actor: str = "cli",
) -> dict[str, object]:
    """Mark a pending or rejected document prepared with its dates."""
    require_date("issued_on", issued_on)
    if expires_on:
        require_date("expires_on", expires_on)
        if expires_on < issued_on:
            raise ValidationError("expires_on is before issued_on")
    if not reference.strip():
        raise ValidationError("reference must be a non-empty string")
    with store.transaction():
        transition_record(store, registry, "export-document", document_id, "prepared", actor=actor)
        return update_record(
            store,
            registry,
            "export-document",
            document_id,
            {"reference": reference, "issued_on": issued_on, "expires_on": expires_on},
            actor=actor,
        )


def verify_document(
    store: Store,
    registry: SpecRegistry,
    document_id: int,
    *,
    verified_by: str,
    on_date: str,
    actor: str = "cli",
) -> dict[str, object]:
    """Verify a prepared document; expired paper cannot verify."""
    require_date("on_date", on_date)
    document = get_record(store, registry, "export-document", document_id)
    expires = str(document["expires_on"])
    if expires and expires < on_date:
        raise ConflictError(f"document {document['code']} expired {expires}")
    if not verified_by.strip():
        raise ValidationError("verified_by must be a non-empty string")
    with store.transaction():
        transition_record(store, registry, "export-document", document_id, "verified", actor=actor)
        return update_record(
            store,
            registry,
            "export-document",
            document_id,
            {"verified_by": verified_by},
            actor=actor,
        )
