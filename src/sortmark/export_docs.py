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

from sortmark.errors import ValidationError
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
