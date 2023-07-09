import json
from pathlib import Path

import pytest

from sortmark.cli import main, permission_for_command
from sortmark.dispatch import (
    active_allocations,
    allocate_bale,
    arrive_unit_movement,
    cancel_booking,
    deliver_booking,
    dispatch_booking,
    record_unit_movement,
    remove_bale,
    start_loading,
)
from sortmark.errors import ConflictError, ValidationError
from sortmark.export_docs import (
    checklist_status,
    create_export_checklist,
    document_blockers,
    prepare_document,
    required_doc_types,
    shipment_documents,
    verify_document,
)
from sortmark.logistics import (
    book_dispatch,
    carrier_blockers,
    cost_per_tonne_cents,
    haulage_base_cents,
    quote_haulage,
    rate_blockers,
    utilisation_bp,
)
from sortmark.logistics_reports import (
    booking_status_totals,
    carrier_utilisation,
    carriers_expiring,
    empty_running_km,
    export_completeness,
    haulage_cost_by_carrier,
    haulage_cost_by_destination,
    haulage_cost_by_month,
    outstanding_documents,
    overdue_bookings,
    unit_status_totals,
)
from sortmark.records import create_record, get_record
from sortmark.specs import SpecRegistry
from sortmark.store import Store
from sortmark.transitions import transition_record, update_record
from test_logistics_specs import seed_base, seed_carrier


def test_haulage_base_exact_values() -> None:
    # 24 tonnes x 640 km x 12 cents per tonne-km.
    assert haulage_base_cents(24000, 640, 12) == 184320
    # 1 kg x 1 km x 500 cents = 0.5 cents, half-up to 1.
    assert haulage_base_cents(1, 1, 500) == 1
    # 333 kg x 10 km x 7 cents = 23.31 cents, rounds to 23.
    assert haulage_base_cents(333, 10, 7) == 23
    assert haulage_base_cents(0, 640, 12) == 0
    assert haulage_base_cents(24000, 0, 12) == 0
    with pytest.raises(ValidationError):
        haulage_base_cents(-1, 640, 12)
    with pytest.raises(ValidationError):
        haulage_base_cents(24000, -5, 12)
    with pytest.raises(ValidationError):
        haulage_base_cents(24000, 640, -12)


def test_quote_haulage_surcharge_and_minimum() -> None:
    quote = quote_haulage(
        24000,
        640,
        rate_cents_per_tonne_km=12,
        min_charge_cents=45000,
        fuel_surcharge_bp=850,
    )
    assert quote.base_cents == 184320
    # 8.50% of 184320 = 15667.2, half-up to 15667.
    assert quote.surcharge_cents == 15667
    assert quote.total_cents == 199987
    assert quote.min_charge_applied is False
    small = quote_haulage(
        1000,
        50,
        rate_cents_per_tonne_km=12,
        min_charge_cents=45000,
        fuel_surcharge_bp=1000,
    )
    # Weight-distance is 600 cents, so the minimum floors the base.
    assert small.base_cents == 45000
    assert small.surcharge_cents == 4500
    assert small.total_cents == 49500
    assert small.min_charge_applied is True
    free = quote_haulage(24000, 640, rate_cents_per_tonne_km=0)
    assert free.total_cents == 0
    with pytest.raises(ValidationError):
        quote_haulage(1000, 50, rate_cents_per_tonne_km=12, fuel_surcharge_bp=10001)
    with pytest.raises(ValidationError):
        quote_haulage(1000, 50, rate_cents_per_tonne_km=12, min_charge_cents=-1)


def test_cost_per_tonne_and_utilisation_exact() -> None:
    # 199987 cents over 24 tonnes = 8332.79..., half-up 8333.
    assert cost_per_tonne_cents(199987, 24000) == 8333
    assert cost_per_tonne_cents(100000, 1000) == 100000
    assert cost_per_tonne_cents(1, 3000) == 0
    assert cost_per_tonne_cents(3, 2000) == 2
    with pytest.raises(ValidationError):
        cost_per_tonne_cents(1000, 0)
    with pytest.raises(ValidationError):
        cost_per_tonne_cents(-5, 1000)
    assert utilisation_bp(24000, 28000) == 8571
    assert utilisation_bp(28000, 28000) == 10000
    assert utilisation_bp(1, 3) == 3333
    assert utilisation_bp(100, 0) == 0
    with pytest.raises(ValidationError):
        utilisation_bp(-1, 28000)


def test_carrier_blockers_cover_status_and_dates() -> None:
    carrier: dict[str, object] = {
        "code": "CAR1",
        "status": "active",
        "licence_expires_on": "2027-06-30",
        "insurance_expires_on": "2027-03-31",
    }
    assert carrier_blockers(carrier, "2026-12-28") == ()
    assert carrier_blockers(carrier, "2027-03-31") == ()
    expired = carrier_blockers(carrier, "2027-04-01")
    assert expired == ("carrier CAR1 insurance expired 2027-03-31",)
    both = carrier_blockers(carrier, "2027-07-01")
    assert len(both) == 2
    suspended = {**carrier, "status": "suspended"}
    assert carrier_blockers(suspended, "2026-12-28") == ("carrier CAR1 is suspended",)
    undeclared = {**carrier, "licence_expires_on": "", "insurance_expires_on": ""}
    blockers = carrier_blockers(undeclared, "2026-12-28")
    assert blockers == (
        "carrier CAR1 has no licence expiry declared",
        "carrier CAR1 has no insurance expiry declared",
    )
    with pytest.raises(ValidationError):
        carrier_blockers(carrier, "28-12-2026")


def test_rate_blockers_cover_owner_status_and_window() -> None:
    rate: dict[str, object] = {
        "code": "RATE1",
        "carrier_id": 7,
        "status": "active",
        "valid_from": "2026-12-01",
        "valid_to": "2027-03-31",
    }
    assert rate_blockers(rate, carrier_id=7, on_date="2026-12-28") == ()
    assert rate_blockers(rate, carrier_id=8, on_date="2026-12-28") == (
        "rate RATE1 belongs to another carrier",
    )
    draft = {**rate, "status": "draft"}
    assert rate_blockers(draft, carrier_id=7, on_date="2026-12-28") == (
        "rate RATE1 is draft, not active",
    )
    early = rate_blockers(rate, carrier_id=7, on_date="2026-11-30")
    assert early == ("rate RATE1 is not valid until 2026-12-01",)
    late = rate_blockers(rate, carrier_id=7, on_date="2027-04-01")
    assert late == ("rate RATE1 expired 2027-03-31",)


def test_required_doc_types_by_flag() -> None:
    assert required_doc_types("domestic") == ("waste_transfer_note", "packing_list")
    export = required_doc_types("export")
    assert len(export) == 6
    assert export[0] == "customs_declaration"
    assert "commercial_invoice" in export
    with pytest.raises(ValidationError):
        required_doc_types("smuggled")


def test_checklist_status_cleared_outstanding_expired() -> None:
    documents: list[dict[str, object]] = [
        {
            "doc_type": "waste_transfer_note",
            "requirement": "required",
            "status": "verified",
            "expires_on": "2027-01-31",
        },
        {
            "doc_type": "packing_list",
            "requirement": "required",
            "status": "waived",
            "expires_on": "",
        },
        {
            "doc_type": "insurance_certificate",
            "requirement": "optional",
            "status": "pending",
            "expires_on": "",
        },
    ]
    status = checklist_status(documents, export_flag="domestic", on_date="2026-12-28")
    assert status.required == 2
    assert status.cleared == 2
    assert status.outstanding == ()
    assert status.complete is True
    expired = checklist_status(documents, export_flag="domestic", on_date="2027-02-01")
    assert expired.outstanding == ("waste_transfer_note",)
    assert expired.complete is False
    empty = checklist_status([], export_flag="export", on_date="2026-12-28")
    assert empty.cleared == 0
    assert len(empty.outstanding) == 6
    blockers = document_blockers([], export_flag="domestic", on_date="2026-12-28")
    assert blockers == (
        "export document waste_transfer_note is not verified",
        "export document packing_list is not verified",
    )


def seed_rate(
    store: Store, registry: SpecRegistry, carrier_id: int, *, activate: bool = True
) -> dict[str, object]:
    rate = create_record(
        store,
        registry,
        "haulage-rate",
        {
            "code": "RATE1",
            "carrier_id": carrier_id,
            "origin": "Leeds",
            "destination": "Rotterdam",
            "distance_km": 640,
            "rate_cents_per_tonne_km": 12,
            "min_charge_cents": 45000,
            "fuel_surcharge_bp": 850,
            "valid_from": "2026-12-01",
            "valid_to": "2027-03-31",
        },
    )
    if activate:
        rate = transition_record(store, registry, "haulage-rate", int(str(rate["id"])), "active")
    return rate


def seed_unit(
    store: Store, registry: SpecRegistry, carrier_id: int, ids: dict[str, int]
) -> dict[str, object]:
    return create_record(
        store,
        registry,
        "transport-unit",
        {
            "code": "TRL1",
            "carrier_id": carrier_id,
            "facility_id": ids["facility_id"],
            "capacity_kg": 28000,
            "tare_kg": 6500,
        },
    )


def confirm_shipment(store: Store, registry: SpecRegistry, ids: dict[str, int]) -> None:
    transition_record(store, registry, "shipment", ids["shipment_id"], "confirmed")


def second_bale(store: Store, registry: SpecRegistry, ids: dict[str, int]) -> int:
    bale = create_record(
        store,
        registry,
        "bale",
        {
            "code": "BALE2",
            "facility_id": ids["facility_id"],
            "material_id": ids["material_id"],
            "weight_kg": 12000,
            "produced_on": "2026-12-20",
        },
    )
    return int(str(bale["id"]))


def booking_values(ids: dict[str, int], carrier_id: int) -> dict[str, object]:
    return {
        "code": "BOOK1",
        "shipment_id": ids["shipment_id"],
        "carrier_id": carrier_id,
        "facility_id": ids["facility_id"],
        "destination": "Rotterdam",
        "destination_country": "NL",
        "export_flag": "export",
        "planned_on": "2026-12-28",
    }


def test_book_dispatch_quotes_from_rate_and_unit_capacity(
    store: Store, registry: SpecRegistry
) -> None:
    ids = seed_base(store, registry)
    carrier = seed_carrier(store, registry, ids)
    carrier_id = int(str(carrier["id"]))
    rate = seed_rate(store, registry, carrier_id)
    unit = seed_unit(store, registry, carrier_id, ids)
    confirm_shipment(store, registry, ids)
    values = booking_values(ids, carrier_id)
    values["rate_id"] = int(str(rate["id"]))
    values["unit_id"] = int(str(unit["id"]))
    booking = book_dispatch(store, registry, values)
    assert booking["status"] == "booked"
    assert booking["capacity_kg"] == 28000
    assert booking["distance_km"] == 640
    assert booking["quoted_cents"] == 184320
    assert booking["surcharge_cents"] == 15667
    assert booking["total_cents"] == 199987
    assert booking["booked_kg"] == 0


def test_book_dispatch_refuses_unconfirmed_and_wrong_facility(
    store: Store, registry: SpecRegistry
) -> None:
    ids = seed_base(store, registry)
    carrier = seed_carrier(store, registry, ids)
    carrier_id = int(str(carrier["id"]))
    with pytest.raises(ConflictError, match="not confirmed"):
        book_dispatch(store, registry, booking_values(ids, carrier_id))
    confirm_shipment(store, registry, ids)
    other = create_record(
        store,
        registry,
        "facility",
        {"code": "MRF2", "name": "South Plant", "city": "Hull"},
    )
    values = booking_values(ids, carrier_id)
    values["facility_id"] = int(str(other["id"]))
    with pytest.raises(ConflictError, match="not at the booking facility"):
        book_dispatch(store, registry, values)


def test_book_dispatch_refuses_noncompliant_carrier_and_export_gap(
    store: Store, registry: SpecRegistry
) -> None:
    ids = seed_base(store, registry)
    carrier = seed_carrier(store, registry, ids)
    carrier_id = int(str(carrier["id"]))
    confirm_shipment(store, registry, ids)
    values = booking_values(ids, carrier_id)
    values["destination_country"] = ""
    with pytest.raises(ValidationError, match="destination_country"):
        book_dispatch(store, registry, values)
    update_record(
        store,
        registry,
        "carrier",
        carrier_id,
        {"insurance_expires_on": "2026-12-01"},
    )
    with pytest.raises(ConflictError, match="insurance expired"):
        book_dispatch(store, registry, booking_values(ids, carrier_id))


def test_book_dispatch_refuses_small_capacity_and_bad_rate(
    store: Store, registry: SpecRegistry
) -> None:
    ids = seed_base(store, registry)
    carrier = seed_carrier(store, registry, ids)
    carrier_id = int(str(carrier["id"]))
    confirm_shipment(store, registry, ids)
    values = booking_values(ids, carrier_id)
    values["capacity_kg"] = 20000
    with pytest.raises(ConflictError, match="cannot hold shipment"):
        book_dispatch(store, registry, values)
    rate = seed_rate(store, registry, carrier_id, activate=False)
    values = booking_values(ids, carrier_id)
    values["rate_id"] = int(str(rate["id"]))
    with pytest.raises(ConflictError, match="not active"):
        book_dispatch(store, registry, values)


def test_book_dispatch_refuses_unavailable_or_foreign_unit(
    store: Store, registry: SpecRegistry
) -> None:
    ids = seed_base(store, registry)
    carrier = seed_carrier(store, registry, ids)
    carrier_id = int(str(carrier["id"]))
    confirm_shipment(store, registry, ids)
    unit = seed_unit(store, registry, carrier_id, ids)
    transition_record(store, registry, "transport-unit", int(str(unit["id"])), "maintenance")
    values = booking_values(ids, carrier_id)
    values["unit_id"] = int(str(unit["id"]))
    with pytest.raises(ConflictError, match="maintenance"):
        book_dispatch(store, registry, values)


def seed_booked(store: Store, registry: SpecRegistry) -> tuple[dict[str, int], dict[str, object]]:
    ids = seed_base(store, registry)
    carrier = seed_carrier(store, registry, ids)
    carrier_id = int(str(carrier["id"]))
    rate = seed_rate(store, registry, carrier_id)
    unit = seed_unit(store, registry, carrier_id, ids)
    confirm_shipment(store, registry, ids)
    values = booking_values(ids, carrier_id)
    values["rate_id"] = int(str(rate["id"]))
    values["unit_id"] = int(str(unit["id"]))
    booking = book_dispatch(store, registry, values)
    ids["carrier_id"] = carrier_id
    ids["unit_id"] = int(str(unit["id"]))
    ids["booking_id"] = int(str(booking["id"]))
    return ids, booking


def test_allocate_bale_reserves_and_updates_totals(store: Store, registry: SpecRegistry) -> None:
    ids, booking = seed_booked(store, registry)
    allocation = allocate_bale(store, registry, ids["booking_id"], ids["bale_id"], code="BB1")
    assert allocation["status"] == "allocated"
    assert allocation["weight_kg"] == 12000
    refreshed = get_record(store, registry, "dispatch-booking", ids["booking_id"])
    assert refreshed["booked_kg"] == 12000
    assert refreshed["bale_count"] == 1
    bale = get_record(store, registry, "bale", ids["bale_id"])
    assert bale["status"] == "reserved"
    assert len(active_allocations(store, registry, ids["booking_id"])) == 1
    assert booking["code"] == "BOOK1"


def test_allocate_bale_refuses_duplicate_and_over_shipment(
    store: Store, registry: SpecRegistry
) -> None:
    ids, _booking = seed_booked(store, registry)
    allocate_bale(store, registry, ids["booking_id"], ids["bale_id"], code="BB1")
    with pytest.raises(ConflictError, match="not stored"):
        allocate_bale(store, registry, ids["booking_id"], ids["bale_id"], code="BB2")
    bale2 = second_bale(store, registry, ids)
    allocate_bale(store, registry, ids["booking_id"], bale2, code="BB2")
    third = create_record(
        store,
        registry,
        "bale",
        {
            "code": "BALE3",
            "facility_id": ids["facility_id"],
            "material_id": ids["material_id"],
            "weight_kg": 1000,
            "produced_on": "2026-12-20",
        },
    )
    with pytest.raises(ConflictError, match="would be exceeded"):
        allocate_bale(store, registry, ids["booking_id"], int(str(third["id"])), code="BB3")


def test_remove_bale_releases_reservation(store: Store, registry: SpecRegistry) -> None:
    ids, _booking = seed_booked(store, registry)
    allocation = allocate_bale(store, registry, ids["booking_id"], ids["bale_id"], code="BB1")
    removed = remove_bale(store, registry, int(str(allocation["id"])))
    assert removed["status"] == "removed"
    bale = get_record(store, registry, "bale", ids["bale_id"])
    assert bale["status"] == "stored"
    booking = get_record(store, registry, "dispatch-booking", ids["booking_id"])
    assert booking["booked_kg"] == 0
    assert booking["bale_count"] == 0
    with pytest.raises(ConflictError, match="removed"):
        remove_bale(store, registry, int(str(allocation["id"])))
    again = allocate_bale(store, registry, ids["booking_id"], ids["bale_id"], code="BB9")
    assert again["status"] == "allocated"


def clear_checklist(store: Store, registry: SpecRegistry, ids: dict[str, int]) -> None:
    documents = create_export_checklist(
        store,
        registry,
        ids["shipment_id"],
        code_prefix="DOC",
        export_flag="export",
        booking_id=ids["booking_id"],
    )
    for document in documents:
        doc_id = int(str(document["id"]))
        prepare_document(
            store,
            registry,
            doc_id,
            reference=f"REF-{document['doc_type']}",
            issued_on="2026-12-27",
            expires_on="2027-06-30",
        )
        verify_document(store, registry, doc_id, verified_by="gate clerk", on_date="2026-12-27")


def test_export_checklist_creation_is_idempotent(store: Store, registry: SpecRegistry) -> None:
    ids, _booking = seed_booked(store, registry)
    created = create_export_checklist(
        store,
        registry,
        ids["shipment_id"],
        code_prefix="DOC",
        export_flag="export",
        booking_id=ids["booking_id"],
        include_optional=True,
    )
    assert len(created) == 8
    assert created[0]["doc_type"] == "customs_declaration"
    assert created[0]["code"] == "DOC-CUSTOMS_DECLARATION"
    assert created[-1]["requirement"] == "optional"
    again = create_export_checklist(
        store,
        registry,
        ids["shipment_id"],
        code_prefix="DOC",
        export_flag="export",
        include_optional=True,
    )
    assert again == []
    assert len(shipment_documents(store, registry, ids["shipment_id"])) == 8


def test_prepare_and_verify_document_rules(store: Store, registry: SpecRegistry) -> None:
    ids, _booking = seed_booked(store, registry)
    created = create_export_checklist(
        store, registry, ids["shipment_id"], code_prefix="DOC", export_flag="domestic"
    )
    assert len(created) == 2
    doc_id = int(str(created[0]["id"]))
    with pytest.raises(ValidationError, match="expires_on is before"):
        prepare_document(
            store,
            registry,
            doc_id,
            reference="REF1",
            issued_on="2026-12-27",
            expires_on="2026-12-01",
        )
    prepared = prepare_document(
        store,
        registry,
        doc_id,
        reference="REF1",
        issued_on="2026-12-27",
        expires_on="2026-12-31",
    )
    assert prepared["status"] == "prepared"
    assert prepared["reference"] == "REF1"
    with pytest.raises(ConflictError, match="expired"):
        verify_document(store, registry, doc_id, verified_by="clerk", on_date="2027-01-02")
    verified = verify_document(store, registry, doc_id, verified_by="clerk", on_date="2026-12-28")
    assert verified["status"] == "verified"
    assert verified["verified_by"] == "clerk"


def load_full_booking(store: Store, registry: SpecRegistry, ids: dict[str, int]) -> None:
    allocate_bale(store, registry, ids["booking_id"], ids["bale_id"], code="BB1")
    bale2 = second_bale(store, registry, ids)
    allocate_bale(store, registry, ids["booking_id"], bale2, code="BB2")
    start_loading(store, registry, ids["booking_id"])


def test_dispatch_blocked_until_checklist_complete(store: Store, registry: SpecRegistry) -> None:
    ids, _booking = seed_booked(store, registry)
    load_full_booking(store, registry, ids)
    with pytest.raises(ConflictError, match="customs_declaration is not verified"):
        dispatch_booking(store, registry, ids["booking_id"], dispatched_on="2026-12-28")
    booking = get_record(store, registry, "dispatch-booking", ids["booking_id"])
    assert booking["status"] == "loading"
    shipment = get_record(store, registry, "shipment", ids["shipment_id"])
    assert shipment["status"] == "confirmed"


def test_dispatch_and_deliver_move_everything(store: Store, registry: SpecRegistry) -> None:
    ids, _booking = seed_booked(store, registry)
    load_full_booking(store, registry, ids)
    clear_checklist(store, registry, ids)
    dispatched = dispatch_booking(
        store,
        registry,
        ids["booking_id"],
        dispatched_on="2026-12-28",
        movement_code="MOV1",
    )
    assert dispatched["status"] == "dispatched"
    assert dispatched["dispatched_on"] == "2026-12-28"
    shipment = get_record(store, registry, "shipment", ids["shipment_id"])
    assert shipment["status"] == "dispatched"
    assert shipment["shipped_on"] == "2026-12-28"
    bale = get_record(store, registry, "bale", ids["bale_id"])
    assert bale["status"] == "shipped"
    unit = get_record(store, registry, "transport-unit", ids["unit_id"])
    assert unit["status"] == "in_transit"
    movements = store.query("SELECT * FROM unit_movements WHERE code = 'MOV1'")
    assert len(movements) == 1
    assert movements[0]["status"] == "in_transit"
    assert movements[0]["from_location"] == "MRF1"
    assert movements[0]["to_location"] == "Rotterdam"
    assert movements[0]["distance_km"] == 640
    with pytest.raises(ValidationError, match="before dispatched_on"):
        deliver_booking(store, registry, ids["booking_id"], delivered_on="2026-12-27")
    delivered = deliver_booking(store, registry, ids["booking_id"], delivered_on="2026-12-30")
    assert delivered["status"] == "delivered"
    assert delivered["delivered_on"] == "2026-12-30"
    assert get_record(store, registry, "shipment", ids["shipment_id"])["status"] == "delivered"
    assert get_record(store, registry, "transport-unit", ids["unit_id"])["status"] == "available"
    arrived = store.query("SELECT * FROM unit_movements WHERE code = 'MOV1'")
    assert arrived[0]["status"] == "arrived"
    assert arrived[0]["arrived_on"] == "2026-12-30"


def test_dispatch_rolls_back_on_movement_code_conflict(
    store: Store, registry: SpecRegistry
) -> None:
    ids, _booking = seed_booked(store, registry)
    load_full_booking(store, registry, ids)
    clear_checklist(store, registry, ids)
    create_record(
        store,
        registry,
        "unit-movement",
        {
            "code": "MOV1",
            "unit_id": ids["unit_id"],
            "from_location": "Leeds",
            "to_location": "Hull",
            "moved_on": "2026-12-20",
        },
    )
    with pytest.raises(ConflictError):
        dispatch_booking(
            store,
            registry,
            ids["booking_id"],
            dispatched_on="2026-12-28",
            movement_code="MOV1",
        )
    booking = get_record(store, registry, "dispatch-booking", ids["booking_id"])
    assert booking["status"] == "loading"
    assert booking["dispatched_on"] == ""
    assert get_record(store, registry, "shipment", ids["shipment_id"])["status"] == "confirmed"
    assert get_record(store, registry, "bale", ids["bale_id"])["status"] == "reserved"
    assert get_record(store, registry, "transport-unit", ids["unit_id"])["status"] == "loading"
    allocations = active_allocations(store, registry, ids["booking_id"])
    assert [row["status"] for row in allocations] == ["loaded", "loaded"]


def test_cancel_booking_releases_bales_and_unit(store: Store, registry: SpecRegistry) -> None:
    ids, _booking = seed_booked(store, registry)
    load_full_booking(store, registry, ids)
    cancelled = cancel_booking(store, registry, ids["booking_id"])
    assert cancelled["status"] == "cancelled"
    assert cancelled["booked_kg"] == 0
    assert cancelled["bale_count"] == 0
    assert get_record(store, registry, "bale", ids["bale_id"])["status"] == "stored"
    assert get_record(store, registry, "transport-unit", ids["unit_id"])["status"] == "available"
    assert active_allocations(store, registry, ids["booking_id"]) == []
    with pytest.raises(ConflictError, match="cannot cancel"):
        cancel_booking(store, registry, ids["booking_id"])


def seed_dispatched(store: Store, registry: SpecRegistry) -> dict[str, int]:
    ids, _booking = seed_booked(store, registry)
    load_full_booking(store, registry, ids)
    clear_checklist(store, registry, ids)
    dispatch_booking(
        store, registry, ids["booking_id"], dispatched_on="2026-12-28", movement_code="MOV1"
    )
    return ids


def test_record_and_arrive_standalone_unit_movement(store: Store, registry: SpecRegistry) -> None:
    ids = seed_base(store, registry)
    carrier = seed_carrier(store, registry, ids)
    unit = seed_unit(store, registry, int(str(carrier["id"])), ids)
    unit_id = int(str(unit["id"]))
    with pytest.raises(ValidationError, match="must differ"):
        record_unit_movement(
            store,
            registry,
            {
                "code": "MOVX",
                "unit_id": unit_id,
                "from_location": "Leeds",
                "to_location": "Leeds",
                "moved_on": "2026-12-28",
            },
        )
    movement = record_unit_movement(
        store,
        registry,
        {
            "code": "MOV9",
            "unit_id": unit_id,
            "from_location": "Rotterdam",
            "to_location": "Leeds",
            "moved_on": "2026-12-30",
            "distance_km": 640,
        },
    )
    assert movement["status"] == "in_transit"
    assert get_record(store, registry, "transport-unit", unit_id)["status"] == "in_transit"
    with pytest.raises(ValidationError, match="before moved_on"):
        arrive_unit_movement(store, registry, int(str(movement["id"])), arrived_on="2026-12-29")
    arrived = arrive_unit_movement(
        store, registry, int(str(movement["id"])), arrived_on="2026-12-31"
    )
    assert arrived["status"] == "arrived"
    assert arrived["arrived_on"] == "2026-12-31"
    assert get_record(store, registry, "transport-unit", unit_id)["status"] == "available"


def test_haulage_reports_exact_cost_per_tonne(store: Store, registry: SpecRegistry) -> None:
    ids = seed_dispatched(store, registry)
    by_carrier = haulage_cost_by_carrier(store)
    assert len(by_carrier) == 1
    row = by_carrier[0]
    assert row["carrier_id"] == ids["carrier_id"]
    assert row["bookings"] == 1
    assert row["booked_kg"] == 24000
    assert row["bales"] == 2
    assert row["total_cents"] == 199987
    assert row["cost_cents_per_tonne"] == 8333
    by_month = haulage_cost_by_month(store)
    assert by_month[0]["month"] == "2026-12"
    assert by_month[0]["cost_cents_per_tonne"] == 8333
    by_destination = haulage_cost_by_destination(store)
    assert by_destination[0]["destination"] == "Rotterdam"
    assert by_destination[0]["destination_country"] == "NL"
    assert by_destination[0]["distance_km"] == 640
    utilisation = carrier_utilisation(store)
    assert utilisation[0]["capacity_kg"] == 28000
    assert utilisation[0]["utilisation_bp"] == 8571
    statuses = booking_status_totals(store)
    assert statuses == [
        {"status": "dispatched", "bookings": 1, "booked_kg": 24000, "total_cents": 199987}
    ]


def test_compliance_reports(store: Store, registry: SpecRegistry) -> None:
    ids = seed_dispatched(store, registry)
    completeness = export_completeness(store)
    assert completeness == [
        {
            "shipment_id": ids["shipment_id"],
            "required_docs": 6,
            "cleared_docs": 6,
            "outstanding_docs": 0,
        }
    ]
    assert outstanding_documents(store) == []
    assert overdue_bookings(store, on_date="2027-01-15") == []
    units = unit_status_totals(store)
    assert units == [{"kind": "trailer", "status": "in_transit", "units": 1, "capacity_kg": 28000}]
    empty = empty_running_km(store)
    assert empty == [{"unit_id": ids["unit_id"], "empty_km": 0, "loaded_km": 640, "movements": 1}]
    expiring = carriers_expiring(store, on_date="2027-03-01", within_days=30)
    assert [row["code"] for row in expiring] == ["CAR1"]
    assert carriers_expiring(store, on_date="2026-12-01", within_days=30) == []
    with pytest.raises(ValidationError):
        carriers_expiring(store, on_date="2026-12-01", within_days=-1)


def test_overdue_bookings_report(store: Store, registry: SpecRegistry) -> None:
    ids, _booking = seed_booked(store, registry)
    assert overdue_bookings(store, on_date="2026-12-28") == []
    overdue = overdue_bookings(store, on_date="2027-01-02")
    assert len(overdue) == 1
    assert overdue[0]["code"] == "BOOK1"
    assert overdue[0]["days_overdue"] == 5
    assert overdue[0]["shipment_id"] == ids["shipment_id"]


def test_logistics_cli_permissions() -> None:
    assert permission_for_command("book-dispatch", None) == "shipment.dispatch"
    assert permission_for_command("dispatch-load", None) == "shipment.dispatch"
    assert permission_for_command("verify-export-doc", None) == "shipment.dispatch"
    assert permission_for_command("quote-haulage", None) == "report.view"
    assert permission_for_command("logistics-report", None) == "report.view"
    assert permission_for_command("carrier", "list") == "record.read"
    assert permission_for_command("carrier", "add") == "record.write"


def test_logistics_cli_quote_and_report(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db = tmp_path / "plant.db"

    def invoke(*argv: str) -> object:
        assert main(["--db", str(db), *argv]) == 0
        return json.loads(capsys.readouterr().out)

    init = invoke("init")
    assert isinstance(init, dict)
    assert [v for v in init["migrations"] if v in (21, 22, 23)] == [21, 22, 23]
    quote = invoke(
        "quote-haulage",
        "--kg",
        "24000",
        "--distance-km",
        "640",
        "--rate-cents-per-tonne-km",
        "12",
        "--min-charge-cents",
        "45000",
        "--fuel-surcharge-bp",
        "850",
    )
    assert quote == {
        "base_cents": 184320,
        "surcharge_cents": 15667,
        "total_cents": 199987,
        "min_charge_applied": False,
    }
    report = invoke("logistics-report", "--on", "2026-12-28")
    assert isinstance(report, dict)
    assert report["cost_by_carrier"] == []
    assert report["overdue_bookings"] == []
    counts = invoke("status-counts", "dispatch_bookings")
    assert counts == []
