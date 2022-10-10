from sortmark.invoicing import invoice_for_shipment, invoice_total_cents, tax_cents
from sortmark.records import create_record
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record


def test_tax_exact() -> None:
    assert tax_cents(144000, 2000) == 28800  # 20% VAT
    assert invoice_total_cents(144000, 2000) == 172800
    assert tax_cents(1, 5000) == 1  # half cent rounds up
    assert tax_cents(0, 2000) == 0


def test_invoice_for_shipment(store: Store, registry: SpecRegistry) -> None:
    facility = create_record(
        store, registry, "facility", {"code": "MRF1", "name": "N", "city": "Leeds"}
    )
    material = create_record(
        store,
        registry,
        "material",
        {"code": "PET", "name": "PET", "category": "plastic"},
    )
    buyer = create_record(
        store, registry, "party", {"code": "BUYER1", "name": "Repro", "kind": "buyer"}
    )
    shipment = create_record(
        store,
        registry,
        "shipment",
        {
            "code": "SHIP1",
            "facility_id": int(str(facility["id"])),
            "party_id": int(str(buyer["id"])),
            "material_id": int(str(material["id"])),
            "total_kg": 12000,
            "price_cents_per_tonne": 12000,
            "total_cents": 144000,
        },
    )
    invoice = invoice_for_shipment(
        store,
        registry,
        code="INV1",
        shipment_id=int(str(shipment["id"])),
        tax_bp=2000,
        issued_on="2026-12-25",
    )
    assert invoice["amount_cents"] == 144000
    assert invoice["total_cents"] == 172800
    assert invoice["party_id"] == buyer["id"]
    issued = transition_record(store, registry, "invoice", int(str(invoice["id"])), "issued")
    assert issued["status"] == "issued"
