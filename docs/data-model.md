# Data model

Every record in Sortmark is declared once as an entity spec in a
`domain_*.py` module: table name, fields with validators, reference
fields pointing at other entities, and an optional status state
machine. The record engine (`records.py`, including
`transition_record`) and the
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

## Residual disposal and landfill diversion

- `residual-stream` — what sorting cannot sell (fines, rejects,
  glass fines, organics residue, mixed residual, hazardous), with
  expected kilograms per day, the contamination limit its disposal
  route tolerates and the share that could still be diverted, both
  in basis points (`active`, `paused`, `retired`).
- `disposal-contractor` — a permitted disposal operator with gate
  fee, haul rate and landfill tax, each in cents per tonne
  (`active`, `suspended`, `retired`). A suspended contractor cannot
  take new loads.
- `landfill-cell` — a permitted cell with capacity and filled
  weight in kilograms (`open -> filling -> capping -> closed`).
  Filled weight only moves when a disposal load is accepted or an
  accepted load is voided, in the same transaction.
- `disposal-load` — one priced residual load
  (`dispatched -> accepted` or `rejected`, either can be `void`).
  Gate fee, haul, landfill tax and the contamination surcharge are
  stored as separate cent components that sum to the total; the
  surcharge charges the contamination past the stream limit again
  at the gate fee, capped at half the gate fee.
- `diversion-credit` — diverted weight priced at a scheme rate in
  cents per tonne, with an optional bonus in basis points of the
  base value (`issued -> redeemed` or `expired`, either can be
  `void` except redeemed, which is final).
- `leachate-sample` / `gas-flare-reading` — cell monitoring records
  (`recorded -> verified`, either can be `void`). A leachate sample
  past discharge limits caps a cell still taking waste; flare
  verdicts judge methane share, destruction temperature and daily
  uptime.
- `diversion-target` — a period goal for the diverted share of
  inbound weight in basis points, closed `met` or `missed` on its
  actual inbound and diverted kilograms, with the shortfall in
  kilograms reported either way.

## Textile and fibre recovery

- `textile-source` — where collected clothing comes from
  (charity bank, kerbside, retail take-back, commercial,
  municipal), with expected kilograms per week and the
  contamination limit in basis points its lots must meet
  (`active`, `paused`, `retired`).
- `textile-lot` — one received lot (`received -> sorted ->
  processed`, or `rejected` past the source limit). Gross and
  net kilograms and the cotton/polyester/wool/other
  composition in basis points are stored as received; the
  composition sums to 10000.
- `fibre-grade` — a recovered fibre grade (`draft -> active
  -> retired`) with minimum purity in basis points and price
  in cents per kilogram.
- `sorting-line-run` — one lot sorted into reuse, rag and
  fibre kilograms (`recorded -> verified`, either can be
  `void`); residue, yield in basis points and throughput in
  kilograms per hour are derived and stored.
- `garment-reuse-batch` — wearable garments graded by wear
  score (`graded -> listed -> sold`, or `downgraded`), priced
  per kilogram by wear band with the total in cents stored.
- `rag-cutting-order` — rag feedstock cut to order
  (`planned -> cutting -> completed`, or `cancelled`), with
  output, waste, yield and total cents stored at completion.
- `fibre-bale` — pressed recovered fibre (`pressed -> stored
  -> sold`, or `rejected`); the grade price is snapshotted
  and the purity band shares it in the stored total.
- `textile-target` — a period goal for recovered kilograms,
  closed `met` or `missed` with attainment in basis points
  and the shortfall reported either way.

## Glass cullet processing

- `cullet-source` — where recovered glass arrives from (kerbside,
  bottle bank, commercial, deposit return, internal reject,
  mixed), with its usual colour, the contamination limit the
  plant tolerates from it and its purchase price in cents per
  tonne (`active`, `paused`, `retired`).
- `cullet-lot` — one inbound lot with an exact colour mix in
  basis points (clear, green, amber, other; the mix must sum to
  10000) and measured contamination and moisture
  (`received -> accepted` or `rejected`, accepted lots move to
  `processed` when fully sorted, either can be `void`).
- `cullet-bunker` — one-colour storage with capacity and stock
  in kilograms (`open`, `sealed`, `closed`). Stock only moves
  when a sort run lands, a furnace feed or shipment draws it
  down, or one of those is voided, in the same transaction, and
  never goes negative or past capacity.
- `colour-sort-run` — one optical sorter pass over a lot into a
  bunker (`completed`, can be `void`); accepted, reject and
  fines kilograms sum to the input exactly, with measured colour
  purity in basis points.
- `cullet-check` — a contamination check against a furnace grade
  (flint, green container, amber container, mixed melt,
  aggregate) with ceramic, metal and organic fractions and
  moisture in basis points (`recorded -> verified`, either can
  be `void`). A failing check rejects an accepted lot.
- `furnace-feed-batch` — a bunker drawdown into a furnace batch
  (`fed`, can be `void`), with the cullet share of the recipe in
  basis points; the grade must accept the bunker colour.
- `cullet-shipment` — one priced outbound shipment
  (`dispatched -> delivered`, dispatched can be `void`). Gross,
  contamination deduction past the grade allowance, haul and net
  are stored as separate cent components that reconcile.
- `glass-target` — a period goal for the recovered share of
  inbound glass in basis points, closed `met` or `missed` on its
  actual inbound and recovered kilograms, with attainment and
  the kilogram shortfall reported either way.

## Scrap metals sorting and trading

- `metal-source` — a contracted scrap supplier stream
  (demolition, manufacturing, municipal, automotive, appliance
  or mixed) with contracted kilograms per month and the
  expected ferrous share in basis points (`active`,
  `suspended`, `retired`).
- `metal-lot` — one received scrap lot of a metal type (steel,
  cast iron, aluminium, copper, brass, stainless, zinc, lead
  or mixed) with gross kilograms, moisture, contamination and
  ferrous shares, and a cents-per-kilogram price. Accepting a
  lot gates it on moisture and contamination and stores the
  total with the deduction applied and rounded half-up once
  (`received -> accepted -> separated -> processed`, or
  `quarantined` / `rejected` at the gate).
- `magnet-separation-run` / `eddy-current-run` — separation
  passes over a lot (`recorded -> verified`, either can be
  `void`). The magnet splits ferrous from non-ferrous and
  recovery is judged against the lot's expected ferrous; the
  eddy separator recovers non-ferrous metal from residue and
  marks the lot processed. Outputs past the input are refused.
- `metal-grade` — a saleable grade (heavy melt, shredded,
  busheling, UBC, extrusion, wire or mixed) for a metal type,
  with a cents-per-kilogram price and moisture/contamination
  caps (`draft -> active -> retired`). Activating an unpriced
  grade prices it from the base metal price and grade band.
- `shear-order` — oversize pieces sheared to a target length
  (`planned -> in_progress -> completed`, or `cancelled`),
  completed with exact yield, scrap and loss shares.
- `metal-bale` — baled metal with millimetre dimensions,
  density in kilograms per cubic metre and a per-kilogram
  total (`stored -> reserved -> shipped`, or `rejected`).
  Bales under the density floor are refused at booking.
- `metal-target` — a period recovery goal in kilograms for a
  metal type, closed `met` or `missed` on its actual weight
  with attainment in basis points and the shortfall stated.

## Plastics, paper and e-waste

- Plastics: `resin-type`, `plastic-bale` (graded by
  contamination basis points), `contamination-sample`,
  `wash-line-run`, `flake-batch`, `extrusion-run`, `pellet-lot`
  (priced by purity band) and `plastic-shipment`.
- Paper: `paper-grade`, `paper-bale` (moisture-corrected dry
  weight), `moisture-test`, `pulper-batch`, `fibre-lot`,
  `repulp-run`, `paper-shipment` and `reject-load`.
- E-waste: `device-intake`, `dismantle-batch`,
  `circuit-board-lot`, `battery-lot` (hazard score; high and
  critical lots quarantined), `cable-lot`,
  `hazardous-component`, `ewaste-shipment` and
  `data-destruction-cert`.

## Tyres, timber and RDF

- Tyres: `tyre-source`, `tyre-lot` (gated on wear against its
  source), `shred-batch`, `crumb-lot` (priced by purity band),
  `steel-wire-lot`, `textile-fluff-lot`, `rubber-shipment`
  and `tyre-target`.
- Timber: `timber-source`, `timber-lot` (judged on moisture
  and contamination against its source), `chip-batch`,
  `chip-lot`, `mulch-lot`, `contamination-check`,
  `biomass-shipment` and `timber-target`.
- RDF and aggregates: `rdf-feedstock` (gated and valued on
  chlorine and moisture), `rdf-batch` (screened into RDF,
  aggregate, fines and reject outputs), `rdf-bale`,
  `aggregate-lot`, `fines-lot`, `calorific-test`,
  `rdf-shipment` and `rdf-target`.

## Migrations

Schema changes are ordered, append-only migrations registered per
domain area (`schema_*.py`). Each migration runs in its own
transaction and is recorded in `schema_migrations`; re-running
`init` is a no-op. Existing migrations are never edited — a schema
change is always a new version.
