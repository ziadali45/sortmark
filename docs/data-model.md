# Data model

Every record in Sortmark is declared once as an entity spec in a
`domain_*.py` module: table name, fields with validators, reference
fields pointing at other entities, and an optional status state
machine. The record engine (`records.py`, `transitions.py`) and the
CLI entity groups are both driven from those specs, so the rules
below hold for every entity without per-entity code.

## Conventions

- Every entity has an integer `id` primary key and a unique human
  `code` (uppercase letters, digits, `-` and `_`, at most 32
  characters). Codes are normalised to uppercase on write.
- Money is always integer cents (`*_cents`). There are no floats
  anywhere in the schema; tax and contamination percentages are
  integer basis points (`*_bp`, 10000 = 100.00%).
- Weights are integer kilograms (`*_kg`). Dates are ISO calendar
  dates (`YYYY-MM-DD`, `*_on`); datetimes are ISO timestamps.
- Reference fields (`*_id`) are checked against the target table
  before insert or update, and the database enforces them with
  foreign keys as a second line of defence.
- Status fields only move along the transitions declared in the
  spec. An illegal move raises a typed `TransitionError` listing
  the allowed targets; there is no way to set status directly
  through `update` semantics other than the transition command.
- Every create, update and transition writes an append-only audit
  row in the same transaction, recording actor, action, entity,
  record id and the changed values as JSON.

## Core entities

- `facility` — a plant site (`active`, `suspended`, `closed`) with
  city and environmental permit reference.
- `material` — a recoverable stream (plastic, paper, cardboard,
  glass, metal, organic, textile, mixed, residue) with target and
  reject contamination thresholds in basis points and a list price
  in cents per tonne.
- `party` — supplier, buyer, haulier or council, with contact email
  and `active`/`suspended` status.
- `line` — a sorting line at a facility with rated capacity in
  kilograms per hour (`running`, `maintenance`, `stopped`).

## Operations entities

- `load` — an inbound vehicle load: gross, tare and computed net
  kilograms, measured contamination, arrival date. Loads move
  `received -> accepted -> processed`, or `received -> rejected`
  when contamination exceeds the material reject threshold.
- `bale` — baled output from a facility and material, optionally
  from a named line, with weight, contamination, grade band
  (`a`, `b`, `c`, `reject`) and `stored -> reserved -> shipped`
  lifecycle.
- `shipment` — outbound bales to a buyer party: bale count, total
  kilograms, price per tonne and computed total cents, moving
  `draft -> confirmed -> dispatched -> delivered` or `cancelled`.
- `equipment` — balers, conveyors, optical sorters, shredders and
  loaders with install date, service interval in days and last
  service date; `equipment-due` reports overdue servicing.
- `incident` — safety or environmental incidents with severity
  (`minor`, `major`, `critical`) and an
  `open -> investigating -> resolved -> closed` lifecycle.

## Quality, maintenance and invoicing

- `sample` — a quality sample of a material at a facility with
  contamination and moisture in basis points
  (`recorded -> verified`, either can be `void`).
- `work-order` — maintenance work against equipment with priority
  and `open -> in_progress -> done` lifecycle.
- `invoice` — integer-cent amount, tax basis points and computed
  total, optionally linked to a shipment, moving
  `draft -> issued -> paid` or `void`. Tax is rounded half-up to
  the nearest cent exactly once, at invoice level.

## Stock, runs and contracts

- `movement` — a signed stock movement (inbound, baled, shipped,
  residue, adjustment) for a material at a facility. Stock balance
  is the sum of movements; there is no separate stock table to
  drift out of sync.
- `run` — one sorting-line shift with input, output and residue
  kilograms and downtime minutes. Yield is output over input in
  basis points, computed exactly.
- `contract` — a party/material agreement with price per tonne,
  minimum kilograms per month and a start/end window
  (`draft -> active -> expired` or `terminated`).

## Maintenance, inbound quality and logistics

- `maintenance-schedule` / `work-order` / `spare-part` /
  `work-order-part` / `spare-movement` / `downtime-event` —
  preventive schedules generate work orders; spare issues charge
  the work order from a stock ledger in the same transaction;
  downtime feeds exact availability basis points.
- `supplier-scorecard` / `contamination-audit` / `audit-finding` /
  `rejection-appeal` / `sampling-plan` / `sampling-event` —
  scorecards are built from decided loads only and publishing
  supersedes the previous edition atomically; appeals persist exact
  reversal cents; sampling plans retire atomically on activation.
- `carrier` / `haulage-rate` / `transport-unit` /
  `dispatch-booking` / `booking-bale` / `unit-movement` /
  `export-document` — dispatch is gated on carrier compliance,
  full load and export checklist completeness, and moves booking,
  shipment, bales and unit in one transaction.

## Migrations

Schema changes are ordered, append-only migrations registered per
domain area (`schema_*.py`). Each migration runs in its own
transaction and is recorded in `schema_migrations`; re-running
`init` is a no-op. Existing migrations are never edited — a schema
change is always a new version.
