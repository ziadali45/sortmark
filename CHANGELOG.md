# Changelog

All notable changes to Sortmark are recorded here. The format follows
Keep a Changelog; versions follow semantic versioning.

## [1.0.0] - 2026-12-27

### Changed

- Structural deduplication across the whole codebase: a shared
  record type, declarative atomic transactions, one registry and
  validation home, shared CLI flag factories and report handlers,
  and SQL aggregation for fire, collections and warehouse
  reports. Behaviour and output shapes are unchanged.
- Documentation now points at the real record-engine and
  spec-builder modules.

### Fixed

- User activation and suspension checks and settlement reads
  now run inside the write transaction.

## [0.11.0] - 2026-12-26

### Added

- Tyres and rubber recycling: tyre sources and lots gated on
  wear, shred batches, crumb lots priced by purity band,
  steel-wire and textile-fluff lots, rubber shipments, and
  tyre recovery targets.
- Timber and wood recycling: timber sources and lots judged
  on moisture and contamination, chip batches and lots, mulch
  lots, contamination checks, biomass shipments, and timber
  recovery targets.
- RDF and aggregates: feedstock gated and valued on chlorine
  and moisture, batches screened into RDF, aggregate, fines
  and reject outputs, RDF bales, aggregate and fines lots,
  calorific tests, RDF shipments, and RDF targets
  (1749 leaf commands).

## [0.10.0] - 2026-12-26

### Added

- Plastics recycling: resin types, bales graded by
  contamination, contamination samples, wash-line runs, flake
  batches, extrusion runs, pellet lots priced by purity band,
  and plastic shipments.
- Paper and cardboard recycling: paper grades, bales gated on
  moisture with dry-weight correction, moisture tests, pulper
  batches, fibre lots, repulp runs with reject loads, and
  shipments priced by grade and moisture.
- E-waste dismantling: device intakes with recovery value,
  dismantle batches, circuit-board and cable lots, battery lots
  classified by hazard score with quarantine, hazardous
  components, shipments, and data-destruction certificates
  (1601 leaf commands).

### Fixed

- `status-counts` now covers every registry table with a status
  column, not only the static core set.

## [0.9.0] - 2026-12-26

### Added

- Textile and fibre recovery: textile sources and lots with
  fibre composition in basis points, sorting line runs with
  yield and throughput, garment reuse batches graded by wear,
  rag cutting orders, fibre bales priced by grade and purity
  band, and textile recovery targets.
- Glass cullet processing: cullet sources and lots with exact
  colour mixes and gate verdicts, one-colour bunkers, optical
  colour sorting with exact mass balance, contamination checks
  against furnace grade limits, furnace feed batches with virgin
  displacement, priced cullet shipments with contamination
  deductions, and glass recovery targets.
- Scrap metals sorting and trading: contracted metal sources,
  lots gated and priced per kilogram with moisture and
  contamination deducted half-up once, magnet and eddy-current
  separation with exact recovery shares, saleable grades,
  shear orders with yield and scrap shares, density-checked
  metal bales, and period recovery targets (1452 leaf
  commands).

## [0.8.0] - 2026-12-26

### Added

- Organics and composting: feedstock gate verdicts, windrows
  formed from accepted batches, turning temperature compliance,
  screening shares, maturity grading, digestate tanks, biogas
  readings with energy and flare standing, and grade-priced
  compost dispatch.
- Residual disposal: residual streams, disposal contractors,
  landfill cells with fill standing, priced disposal loads,
  diversion credits, leachate samples capping failing cells,
  gas flare readings and diversion targets.
- Carbon accounting: emission factors, GHG inventories closing on
  scope totals, carbon activity with snapshotted factors, offset
  credits and retirements, reduction projects, verification
  statements and carbon targets (1303 leaf commands).
- Read-only HTTP health probe endpoints (`/health`, `/ready`,
  `/metrics`) via `serve-health`.

### Changed

- Status totals across lab, energy, safety and logistics reports
  go through one shared allowlisted helper; warehouse and
  services aggregates moved from Python into SQL.

## [0.7.0] - 2026-12-26

### Added

- Fire prevention: fire zones with stock ceilings, extinguisher
  servicing, alarm tests restricting zones, hydrant checks,
  thermal cameras and alarms, hot load containment, fire watches.
- Packaging: items, batches with FIFO issues, usage, pallet
  pools, label batches, wrap checks, counts, supplier returns.
- Collections: rounds, stops, container assets and deliveries,
  missed collections, crews, round weighings, service points.
- Compliance: accreditations, evidence notes, producer returns,
  regulatory submissions, permit returns, obligations, regulator
  visits.
- Water: sources with daily limits, tanks and readings, dust
  suppression runs, washdowns, quality tests restricting failing
  sources, leak reports, water targets (1145 leaf commands).

### Fixed

- Water cost rounding goes through the shared `div_half_up`;
  signed variance basis points through shared `share_bp`.
- `record_noise` returns a dict like every other operation.
- Yard and stockpile totals aggregate in SQL, not in Python.

## [0.6.0] - 2026-12-26

### Added

- Procurement: purchase requisitions with tier-gated approval,
  purchase orders, goods receipts and three-way supplier invoice
  matching with exact cent totals.
- Fleet and fuel: fuel tanks, deliveries and issues with tank
  balance checks, odometer readings, vehicle inspections, tyre
  records, fleet services and driver licence checks.
- Warehouse: storage bays, stockpiles and surveys, inventory
  counts with signed variance, quarantine holds, bay movements,
  loading slots, stock valuation, ageing, outlook and alerts
  (903 leaf commands).

### Fixed

- Records can no longer be created directly in a non-default
  status; status moves only through declared transitions.
- Import validates required columns and values before writing,
  and failed imports leave existing data unchanged.
- Check-then-write operations, including plan freezing, shift
  rostering and role assignment, run inside the write
  transaction.

## [0.5.0] - 2026-12-26

### Added

- Energy and utilities: meters and readings with rollover,
  banded tariffs, bill reconciliation and allocation, demand
  events, renewable certificates, carbon ledger and targets.
- Finance planning: cost centres, budgets, accruals, capex
  projects and spend, fixed assets with depreciation, and
  forecast revisions.
- Site services: cleaning/pest/security schedules and visits,
  patrols, key loans, uniform issue and facility inspections.
- Production planning: plans and lines, line capacity,
  material forecasts and availability, capacity reservations,
  downtime windows and variance reviews (765 leaf commands).
- Opt-in Sentry error tracking, container healthcheck, and a
  tag-triggered release workflow.

### Fixed

- Domain reads that filtered in Python no longer truncate at a
  hard row cap; they page through every matching record.
- Check-then-write operations run inside an immediate
  transaction, so concurrent CLI processes cannot race them.

## [0.4.0] - 2026-12-25

### Added

- Safety and compliance: permits to work, risk assessments,
  hazards, PPE issue, lockout/tagout, inspections, drills,
  training and incident corrective actions.
- Output quality lab: chain-of-custody samples, spec limits,
  judged test results, quality certificates, buyer claims priced
  by a marginal deduction schedule and calibration checks.
- Contracts and tenders: tender scoring and award, contract
  lines, amendments, milestones, index-linked price reviews and
  service credits (533 leaf commands).

### Fixed

- Import foreign-key violations now roll the whole import back
  instead of being detected after commit; reopening a store
  restores WAL journaling; turnaround grouping columns are
  allowlisted; missing emission readings raise `NotFoundError`.

## [0.3.0] - 2026-12-25

### Added

- Maintenance and spares: preventive schedules, work orders with
  exact labour/parts costing, spare stock ledger, downtime and
  availability reporting.
- Inbound quality: supplier scorecards, contamination audits and
  findings, rejection appeals with exact reversals, sampling plans
  and events.
- Outbound logistics: carriers and haulage rates, dispatch bookings
  gated on export checklist completeness, bale allocation, unit
  movements and cost-per-tonne reporting (361 leaf commands).

### Changed

- Large logic modules split at real seams (maintenance, inbound
  quality, logistics, CLI ops, payments, shifts, emissions,
  settlements); duplicated basis-point and row helpers unified.

## [0.2.0] - 2026-12-25

### Added

- People and gate: roles, users, shifts, gate passes, vehicles,
  visitors, with permission checks, rostering and weighbridge
  movements.
- Residue and environment: disposal sites, residue loads with
  itemised cost, emission and effluent classification, permit
  conditions.
- Commercial: price indexes, settlements, payments allocated
  oldest-first, credit notes, rebates and deductions.
- Operational CLI commands for the domain logic (211 leaf
  commands), `--as-user` permission enforcement, and
  `SORTMARK_DB`/`SORTMARK_ACTOR` environment defaults.

### Fixed

- Status changes only via transitions; multi-step operations are
  single transactions; import validates columns and values against
  entity specs; settlement price, rebate rate and shipment count
  persist; one shared rounding rule for all money arithmetic.

## [0.1.0] - 2026-12-25

### Added

- Spec-driven record engine with audit log, state transitions and
  reference checks over SQLite with ordered migrations.
- Core entities: facilities, materials, parties, sorting lines.
- Operations entities: inbound loads, bales, shipments, equipment,
  incidents.
- Domain rules: weighbridge net weight, contamination acceptance,
  bale grading bands, integer-cent shipment pricing.
- CLI with entity groups, receive/grade/price commands, mass-balance
  and equipment-due reports, health and Prometheus metrics.
- JSON export/import with schema validation and SQLite backup.
