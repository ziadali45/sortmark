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
)
