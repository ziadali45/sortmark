"""Logistics reports: haulage cost, carrier and export compliance.

Every figure is aggregated in SQL; the only Python arithmetic is
the exact cents-per-tonne division through :mod:`sortmark.money`,
so a reported rate reproduces from the stored totals. Bookings
count toward cost once dispatched (or delivered): a draft quote is
not yet money spent, and a cancelled booking never travelled.
"""

from __future__ import annotations

from sortmark.logistics import cost_per_tonne_cents, utilisation_bp
from sortmark.store import Store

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
