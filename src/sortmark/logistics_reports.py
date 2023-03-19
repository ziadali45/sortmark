"""Logistics reports: haulage cost, carrier and export compliance.

Every figure is aggregated in SQL; the only Python arithmetic is
the exact cents-per-tonne division through :mod:`sortmark.money`,
so a reported rate reproduces from the stored totals. Bookings
count toward cost once dispatched (or delivered): a draft quote is
not yet money spent, and a cancelled booking never travelled.
"""

from __future__ import annotations

from sortmark.errors import ValidationError
from sortmark.logistics import cost_per_tonne_cents, utilisation_bp
from sortmark.store import Store
from sortmark.validation import require_date

TRAVELLED = "status IN ('dispatched', 'delivered')"


def _with_cost_per_tonne(rows: list[dict[str, object]]) -> list[dict[str, object]]:
    enriched: list[dict[str, object]] = []
    for row in rows:
        total_cents = int(str(row["total_cents"]))
        booked_kg = int(str(row["booked_kg"]))
        enriched.append(
            {
                **row,
                "cost_cents_per_tonne": (
                    cost_per_tonne_cents(total_cents, booked_kg) if booked_kg > 0 else 0
                ),
            }
        )
    return enriched


def haulage_cost_by_carrier(store: Store) -> list[dict[str, object]]:
    """Travelled bookings, kg and exact cost per tonne, per carrier."""
    rows = store.query(
        "SELECT carrier_id, COUNT(*) AS bookings, SUM(booked_kg) AS booked_kg, "
        "SUM(bale_count) AS bales, SUM(quoted_cents) AS quoted_cents, "
        "SUM(surcharge_cents) AS surcharge_cents, SUM(total_cents) AS total_cents "
        f"FROM dispatch_bookings WHERE {TRAVELLED} "
        "GROUP BY carrier_id ORDER BY carrier_id"
    )
    return _with_cost_per_tonne(rows)


def haulage_cost_by_month(store: Store) -> list[dict[str, object]]:
    """Travelled kg and cost per tonne per dispatch month."""
    rows = store.query(
        "SELECT substr(dispatched_on, 1, 7) AS month, COUNT(*) AS bookings, "
        "SUM(booked_kg) AS booked_kg, SUM(total_cents) AS total_cents "
        f"FROM dispatch_bookings WHERE {TRAVELLED} AND dispatched_on != '' "
        "GROUP BY month ORDER BY month"
    )
    return _with_cost_per_tonne(rows)


def haulage_cost_by_destination(store: Store) -> list[dict[str, object]]:
    """Travelled kg and cost per tonne per destination lane."""
    rows = store.query(
        "SELECT destination, destination_country, export_flag, "
        "COUNT(*) AS bookings, SUM(booked_kg) AS booked_kg, "
        "SUM(distance_km) AS distance_km, SUM(total_cents) AS total_cents "
        f"FROM dispatch_bookings WHERE {TRAVELLED} "
        "GROUP BY destination, destination_country, export_flag "
        "ORDER BY destination, destination_country"
    )
    return _with_cost_per_tonne(rows)


def booking_status_totals(store: Store) -> list[dict[str, object]]:
    """Booking count, kg and quoted cents per lifecycle status."""
    return store.query(
        "SELECT status, COUNT(*) AS bookings, SUM(booked_kg) AS booked_kg, "
        "SUM(total_cents) AS total_cents FROM dispatch_bookings "
        "GROUP BY status ORDER BY status"
    )


def carrier_utilisation(store: Store) -> list[dict[str, object]]:
    """Booked versus capacity kg per carrier, fill rate in bp."""
    rows = store.query(
        "SELECT carrier_id, COUNT(*) AS bookings, SUM(booked_kg) AS booked_kg, "
        "SUM(capacity_kg) AS capacity_kg FROM dispatch_bookings "
        f"WHERE {TRAVELLED} GROUP BY carrier_id ORDER BY carrier_id"
    )
    return [
        {
            **row,
            "utilisation_bp": utilisation_bp(
                int(str(row["booked_kg"])), int(str(row["capacity_kg"]))
            ),
        }
        for row in rows
    ]


def overdue_bookings(store: Store, *, on_date: str) -> list[dict[str, object]]:
    """Booked or loading loads whose planned date has passed."""
    require_date("on_date", on_date)
    return store.query(
        "SELECT code, shipment_id, carrier_id, destination, planned_on, "
        "booked_kg, capacity_kg, status, "
        "CAST(julianday(?) - julianday(planned_on) AS INTEGER) AS days_overdue "
        "FROM dispatch_bookings "
        "WHERE status IN ('booked', 'loading') AND planned_on < ? "
        "ORDER BY planned_on, code",
        (on_date, on_date),
    )


def export_completeness(store: Store) -> list[dict[str, object]]:
    """Required documents cleared versus outstanding, per shipment."""
    return store.query(
        "SELECT shipment_id, "
        "SUM(CASE WHEN requirement = 'required' THEN 1 ELSE 0 END) AS required_docs, "
        "SUM(CASE WHEN requirement = 'required' "
        "AND status IN ('verified', 'waived') THEN 1 ELSE 0 END) AS cleared_docs, "
        "SUM(CASE WHEN requirement = 'required' "
        "AND status NOT IN ('verified', 'waived') THEN 1 ELSE 0 END) AS outstanding_docs "
        "FROM export_documents GROUP BY shipment_id ORDER BY shipment_id"
    )


def outstanding_documents(store: Store) -> list[dict[str, object]]:
    """Required documents not yet verified or waived, by shipment."""
    return store.query(
        "SELECT shipment_id, booking_id, doc_type, status, expires_on "
        "FROM export_documents "
        "WHERE requirement = 'required' AND status NOT IN ('verified', 'waived') "
        "ORDER BY shipment_id, doc_type"
    )


def unit_status_totals(store: Store) -> list[dict[str, object]]:
    """Transport units per kind and status, with total capacity."""
    return store.query(
        "SELECT kind, status, COUNT(*) AS units, SUM(capacity_kg) AS capacity_kg "
        "FROM transport_units GROUP BY kind, status ORDER BY kind, status"
    )


def carriers_expiring(
    store: Store, *, on_date: str, within_days: int = 30
) -> list[dict[str, object]]:
    """Active carriers whose licence or insurance lapses soon.

    Undeclared dates are reported too: a carrier with no expiry on
    file cannot dispatch, which is exactly what this report exists
    to surface before a booking is refused at the gate.
    """
    require_date("on_date", on_date)
    if isinstance(within_days, bool) or not isinstance(within_days, int) or within_days < 0:
        raise ValidationError("within_days must be a non-negative integer")
    return store.query(
        "SELECT code, party_id, mode, licence_expires_on, insurance_expires_on "
        "FROM carriers WHERE status = 'active' AND ("
        "licence_expires_on = '' OR insurance_expires_on = '' "
        "OR licence_expires_on <= date(?, '+' || ? || ' days') "
        "OR insurance_expires_on <= date(?, '+' || ? || ' days')) "
        "ORDER BY code",
        (on_date, within_days, on_date, within_days),
    )


def empty_running_km(store: Store) -> list[dict[str, object]]:
    """Unit movement kilometres with and without a booking, per unit."""
    return store.query(
        "SELECT unit_id, "
        "SUM(CASE WHEN booking_id IS NULL THEN distance_km ELSE 0 END) AS empty_km, "
        "SUM(CASE WHEN booking_id IS NOT NULL THEN distance_km ELSE 0 END) AS loaded_km, "
        "COUNT(*) AS movements FROM unit_movements "
        "WHERE status IN ('in_transit', 'arrived') "
        "GROUP BY unit_id ORDER BY unit_id"
    )
