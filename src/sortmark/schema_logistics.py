"""Outbound logistics and export compliance schema.

Migration versions are global and append-only; the logistics slice
owns versions 21 to 23. Money is integer cents, weights integer
kilograms, distances integer kilometres and percentages integer
basis points throughout, matching the rest of the schema. A carrier
is a haulier party with its own licence and insurance dates; a
haulage rate prices one lane per tonne-kilometre; a transport unit
is the trailer or container the bales physically travel in.
References are real foreign keys so a booking can never point at a
shipment, carrier or bale that does not exist, and optional links
(a rate not yet agreed, a unit not yet assigned) are nullable
rather than sentinel ids.
"""

from __future__ import annotations

from sortmark.store import Migration

LOGISTICS_MIGRATIONS: tuple[Migration, ...] = (
    (
        21,
        [
            "CREATE TABLE carriers ("
            "id INTEGER PRIMARY KEY, "
            "code TEXT NOT NULL UNIQUE, "
            "party_id INTEGER NOT NULL REFERENCES parties(id), "
            "mode TEXT NOT NULL DEFAULT 'road', "
            "licence_ref TEXT NOT NULL DEFAULT '', "
            "licence_expires_on TEXT NOT NULL DEFAULT '', "
            "insurance_expires_on TEXT NOT NULL DEFAULT '', "
            "max_payload_kg INTEGER NOT NULL DEFAULT 0, "
            "status TEXT NOT NULL DEFAULT 'active')",
            "CREATE TABLE haulage_rates ("
            "id INTEGER PRIMARY KEY, "
            "code TEXT NOT NULL UNIQUE, "
            "carrier_id INTEGER NOT NULL REFERENCES carriers(id), "
            "facility_id INTEGER REFERENCES facilities(id), "
            "origin TEXT NOT NULL, "
            "destination TEXT NOT NULL, "
            "distance_km INTEGER NOT NULL, "
            "rate_cents_per_tonne_km INTEGER NOT NULL DEFAULT 0, "
            "min_charge_cents INTEGER NOT NULL DEFAULT 0, "
            "fuel_surcharge_bp INTEGER NOT NULL DEFAULT 0, "
            "valid_from TEXT NOT NULL, "
            "valid_to TEXT NOT NULL, "
            "status TEXT NOT NULL DEFAULT 'draft')",
            "CREATE TABLE transport_units ("
            "id INTEGER PRIMARY KEY, "
            "code TEXT NOT NULL UNIQUE, "
            "carrier_id INTEGER REFERENCES carriers(id), "
            "facility_id INTEGER REFERENCES facilities(id), "
            "kind TEXT NOT NULL DEFAULT 'trailer', "
            "capacity_kg INTEGER NOT NULL DEFAULT 0, "
            "tare_kg INTEGER NOT NULL DEFAULT 0, "
            "status TEXT NOT NULL DEFAULT 'available')",
            "CREATE INDEX idx_carriers_party ON carriers (party_id)",
            "CREATE INDEX idx_haulage_rates_carrier_lane "
            "ON haulage_rates (carrier_id, origin, destination)",
            "CREATE INDEX idx_transport_units_status ON transport_units (status)",
        ],
    ),
    (
        22,
        [
            "CREATE TABLE dispatch_bookings ("
            "id INTEGER PRIMARY KEY, "
            "code TEXT NOT NULL UNIQUE, "
            "shipment_id INTEGER NOT NULL REFERENCES shipments(id), "
            "carrier_id INTEGER NOT NULL REFERENCES carriers(id), "
            "rate_id INTEGER REFERENCES haulage_rates(id), "
            "unit_id INTEGER REFERENCES transport_units(id), "
            "facility_id INTEGER NOT NULL REFERENCES facilities(id), "
            "destination TEXT NOT NULL, "
            "destination_country TEXT NOT NULL DEFAULT '', "
            "export_flag TEXT NOT NULL DEFAULT 'domestic', "
            "planned_on TEXT NOT NULL, "
            "dispatched_on TEXT NOT NULL DEFAULT '', "
            "delivered_on TEXT NOT NULL DEFAULT '', "
            "distance_km INTEGER NOT NULL DEFAULT 0, "
            "capacity_kg INTEGER NOT NULL DEFAULT 0, "
            "booked_kg INTEGER NOT NULL DEFAULT 0, "
            "bale_count INTEGER NOT NULL DEFAULT 0, "
            "quoted_cents INTEGER NOT NULL DEFAULT 0, "
            "surcharge_cents INTEGER NOT NULL DEFAULT 0, "
            "total_cents INTEGER NOT NULL DEFAULT 0, "
            "status TEXT NOT NULL DEFAULT 'draft')",
            "CREATE TABLE booking_bales ("
            "id INTEGER PRIMARY KEY, "
            "code TEXT NOT NULL UNIQUE, "
            "booking_id INTEGER NOT NULL REFERENCES dispatch_bookings(id), "
            "bale_id INTEGER NOT NULL REFERENCES bales(id), "
            "weight_kg INTEGER NOT NULL DEFAULT 0, "
            "status TEXT NOT NULL DEFAULT 'allocated')",
            "CREATE TABLE unit_movements ("
            "id INTEGER PRIMARY KEY, "
            "code TEXT NOT NULL UNIQUE, "
            "unit_id INTEGER NOT NULL REFERENCES transport_units(id), "
            "booking_id INTEGER REFERENCES dispatch_bookings(id), "
            "from_location TEXT NOT NULL, "
            "to_location TEXT NOT NULL, "
            "moved_on TEXT NOT NULL, "
            "arrived_on TEXT NOT NULL DEFAULT '', "
            "distance_km INTEGER NOT NULL DEFAULT 0, "
            "status TEXT NOT NULL DEFAULT 'planned')",
            "CREATE INDEX idx_dispatch_bookings_shipment ON dispatch_bookings (shipment_id)",
            "CREATE INDEX idx_dispatch_bookings_carrier_planned "
            "ON dispatch_bookings (carrier_id, planned_on)",
            "CREATE INDEX idx_booking_bales_booking ON booking_bales (booking_id)",
            "CREATE INDEX idx_booking_bales_bale ON booking_bales (bale_id)",
            "CREATE INDEX idx_unit_movements_unit ON unit_movements (unit_id, moved_on)",
        ],
    ),
    (
        23,
        [
            "CREATE TABLE export_documents ("
            "id INTEGER PRIMARY KEY, "
            "code TEXT NOT NULL UNIQUE, "
            "shipment_id INTEGER NOT NULL REFERENCES shipments(id), "
            "booking_id INTEGER REFERENCES dispatch_bookings(id), "
            "doc_type TEXT NOT NULL, "
            "requirement TEXT NOT NULL DEFAULT 'required', "
            "reference TEXT NOT NULL DEFAULT '', "
            "issued_on TEXT NOT NULL DEFAULT '', "
            "expires_on TEXT NOT NULL DEFAULT '', "
            "verified_by TEXT NOT NULL DEFAULT '', "
            "status TEXT NOT NULL DEFAULT 'pending')",
            "CREATE INDEX idx_export_documents_shipment ON export_documents (shipment_id, status)",
            "CREATE INDEX idx_export_documents_booking ON export_documents (booking_id)",
            "CREATE INDEX idx_dispatch_bookings_status_planned "
            "ON dispatch_bookings (status, planned_on)",
            "CREATE INDEX idx_dispatch_bookings_unit ON dispatch_bookings (unit_id)",
            "CREATE INDEX idx_haulage_rates_validity "
            "ON haulage_rates (status, valid_from, valid_to)",
            "CREATE INDEX idx_carriers_status ON carriers (status)",
            "CREATE INDEX idx_transport_units_carrier ON transport_units (carrier_id)",
            "CREATE INDEX idx_unit_movements_booking ON unit_movements (booking_id)",
            "CREATE INDEX idx_booking_bales_status ON booking_bales (status)",
        ],
    ),
)
