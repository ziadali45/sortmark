# Commands

`sortmark` has 1749 leaf commands. Every command prints JSON to
stdout; errors print a JSON object to stderr and exit 1. Global
flags come before the command: `--db PATH` (default `sortmark.db`),
`--actor NAME` (recorded in the audit log, default `cli`) and
`--as-user ID` (require that active user's role permission for the
command; see `docs/security.md`).

## Entity groups

Each entity group has `add`, `list`, `show` and `update`
subcommands, plus `transition` where the entity has a status.
Flags on `add`/`update` come from the entity spec: required fields
are required flags, optional fields take their spec default.

Core: `facility`, `material`, `party`, `line`.
Operations: `load`, `bale`, `shipment`, `equipment`, `incident`.
Quality and invoicing: `sample`, `work-order`, `invoice`.
Stock: `movement`, `run`, `contract`.
People and gate: `role`, `user`, `shift`, `gate-pass`, `vehicle`,
`visitor`.
Environment: `disposal-site`, `residue-load`, `emission-reading`,
`effluent-sample`, `noise-reading`, `permit-condition`.
Commercial: `price-index`, `settlement`, `payment`, `credit-note`,
`rebate`, `deduction`.
Maintenance: `maintenance-schedule`, `work-order`, `spare-part`,
`work-order-part`, `spare-movement`, `downtime-event`.
Inbound quality: `supplier-scorecard`, `contamination-audit`,
`audit-finding`, `rejection-appeal`, `sampling-plan`,
`sampling-event`.
Logistics: `carrier`, `haulage-rate`, `transport-unit`,
`dispatch-booking`, `booking-bale`, `unit-movement`,
`export-document`.
Safety: `safety-permit`, `incident-action`, `risk-assessment`,
`hazard`, `ppe-issue`, `lockout-tagout`, `safety-inspection`,
`safety-drill`, `safety-training`.
Lab: `spec-limit`, `lab-sample`, `lab-test`, `test-result`,
`quality-certificate`, `calibration-check`, `buyer-claim`,
`claim-evidence`.
Contracts: `tender`, `tender-bid`, `contract-line`,
`contract-amendment`, `contract-milestone`, `price-review`,
`service-credit`.
Energy: `energy-meter`, `meter-reading`, `utility-tariff`,
`utility-bill`, `energy-allocation`, `demand-event`,
`renewable-certificate`, `carbon-entry`, `energy-target`.
Finance: `cost-centre`, `budget`, `budget-line`, `accrual`,
`capex-project`, `capex-spend`, `fixed-asset`,
`depreciation-entry`, `forecast-revision`.
Site services: `service-schedule`, `service-visit`,
`security-patrol`, `site-key`, `key-loan`, `uniform-item`,
`uniform-issue`, `facility-inspection`.
Planning: `production-plan`, `plan-line`, `line-capacity`,
`material-forecast`, `material-availability`,
`capacity-reservation`, `downtime-window-plan`,
`plan-variance-review`.
Procurement: `purchase-requisition`, `requisition-line`,
`purchase-order`, `purchase-order-line`, `goods-receipt`,
`receipt-line`, `supplier-invoice`, `invoice-match`.
Fleet: `fuel-tank`, `fuel-delivery`, `fuel-issue`,
`odometer-reading`, `vehicle-inspection`, `tyre-record`,
`fleet-service`, `driver-check`.
Warehouse: `storage-bay`, `stockpile`, `stockpile-survey`,
`inventory-count`, `count-line`, `quarantine-hold`, `bay-movement`,
`loading-slot`.
Fire prevention: `fire-zone`, `extinguisher`, `fire-alarm-test`,
`hydrant-check`, `thermal-camera`, `thermal-alarm`,
`hot-load-event`, `fire-watch`.
Packaging: `packaging-item`, `packaging-batch`,
`packaging-usage`, `pallet-pool`, `label-batch`, `wrap-check`,
`packaging-count`, `supplier-return`.
Collections: `collection-round`, `collection-stop`,
`container-asset`, `container-delivery`, `missed-collection`,
`collection-crew`, `round-weighing`, `service-point`.
Compliance: `accreditation`, `evidence-note`, `producer-return`,
`return-line`, `regulatory-submission`, `permit-return`,
`obligation`, `regulator-visit`.
Water: `water-source`, `water-tank`, `tank-reading`,
`dust-suppression-run`, `washdown-event`, `water-quality-test`,
`leak-report`, `water-target`.
Organics: `feedstock-batch`, `windrow`, `windrow-turning`,
`compost-screening`, `compost-quality-test`, `digestate-tank`,
`biogas-reading`, `compost-dispatch`.
Residual: `residual-stream`, `disposal-contractor`,
`landfill-cell`, `disposal-load`, `diversion-credit`,
`leachate-sample`, `gas-flare-reading`, `diversion-target`.
Carbon: `emission-factor`, `ghg-inventory`, `carbon-activity`,
`offset-credit`, `offset-retirement`, `reduction-project`,
`verification-statement`, `carbon-target`.
Textiles: `textile-source`, `textile-lot`, `fibre-grade`,
`sorting-line-run`, `garment-reuse-batch`, `rag-cutting-order`,
`fibre-bale`, `textile-target`.
Glass: `cullet-source`, `cullet-lot`, `cullet-bunker`,
`colour-sort-run`, `cullet-check`, `furnace-feed-batch`,
`cullet-shipment`, `glass-target`.
Metals: `metal-source`, `metal-lot`, `magnet-separation-run`,
`eddy-current-run`, `metal-grade`, `shear-order`, `metal-bale`,
`metal-target`.
Plastics: `resin-type`, `plastic-bale`, `contamination-sample`,
`wash-line-run`, `flake-batch`, `extrusion-run`, `pellet-lot`,
`plastic-shipment`.
Paper: `paper-grade`, `paper-bale`, `moisture-test`,
`pulper-batch`, `fibre-lot`, `repulp-run`, `paper-shipment`,
`reject-load`.
E-waste: `device-intake`, `dismantle-batch`, `circuit-board-lot`,
`battery-lot`, `cable-lot`, `hazardous-component`,
`ewaste-shipment`, `data-destruction-cert`.
Tyres: `tyre-source`, `tyre-lot`, `shred-batch`, `crumb-lot`,
`steel-wire-lot`, `textile-fluff-lot`, `rubber-shipment`,
`tyre-target`.
Timber: `timber-source`, `timber-lot`, `chip-batch`, `chip-lot`,
`mulch-lot`, `contamination-check`, `biomass-shipment`,
`timber-target`.
RDF: `rdf-feedstock`, `rdf-batch`, `rdf-bale`, `aggregate-lot`,
`fines-lot`, `calorific-test`, `rdf-shipment`, `rdf-target`.

Example:

```bash
sortmark --db plant.db bale add --code B100 --facility-id 1 \
  --material-id 1 --weight-kg 620 --contamination-bp 300 \
  --produced-on 2026-12-25
sortmark --db plant.db bale transition 1 reserved
sortmark --db plant.db bale list --limit 50
```

## Domain commands

- `receive-load` — weigh an inbound load, compute net kilograms and
  accept or reject it against the material contamination threshold.
- `process-load` — mark an accepted load processed.
- `grade-bale` — grade a bale from its contamination band.
- `price-shipment` — value a shipment in integer cents.
- `assign-role` / `revoke-role` — grant or revoke a user's role,
  keeping assignment history.
- `authorize` — answer whether a user holds a permission.
- `expire-passes` — expire issued gate passes past their validity.
- `overdue-passes` — list issued passes past validity.
- `overdue-visitors` — visitors signed in past the allowed dwell.
- `diversion` — diversion rate by facility and month.
- `permit-due` — open permit conditions due within a horizon.
- `receivables-ageing` — outstanding invoice cents by ageing bucket.
- `settlements-report` — settlements by party and month.
- `allocate-payment` — allocate a payment oldest-first across a
  party's open invoices, atomically; remainder stays unallocated.
- `build-settlement` — settle delivered shipments for a party,
  material and period at an index-adjusted price.
- `invoice-shipment` — invoice a priced shipment with tax in bp.
- `apply-credit-note` — apply a credit note to an invoice, capped
  by both balances.
- `schedule-shift` — roster a shift after user, facility, line and
  overlap checks.
- `check-in-vehicle` / `check-out-vehicle` — weighbridge movements
  with payload computation and a gate movement log.
- `sign-in-visitor` / `sign-out-visitor` — visitor sign-in against
  an active host, and sign-out.
- `issue-gate-pass` / `revoke-gate-pass` — issue a drafted pass
  after window checks, or revoke it.
- `activate-user` / `suspend-user` / `deactivate-user` — user
  lifecycle; deactivation revokes every role, and the last active
  admin cannot be suspended or deactivated.
- `plan-residue` — plan a residue load with net weight and an
  estimated disposal cost from the destination site's rates.
- `dispatch-residue` / `accept-residue` / `reject-residue` —
  dispatch enforcing site status and daily capacity, then record
  acceptance or rejection at the site.
- `record-emission` — record a reading with its classification
  computed from value against limit, never supplied.
- `record-effluent` — record and assess a sample in one step;
  returns the sample and its classification.
- `schedule-retest` / `overdue-retests` — move a noncompliant
  sample to retest pending; list samples past their retest date.
- `headcount` — users holding each role, split by active count.

## Maintenance commands

- `open-work-order` / `start-work-order` / `hold-work-order` /
  `resume-work-order` / `cancel-work-order` / `complete-work-order`
  — work-order lifecycle; completion freezes labour and parts cost
  in integer cents and advances any linked schedule, atomically.
- `generate-due-work` — create preventive work orders for schedules
  due on a date, deduplicated.
- `escalate-work-orders` — raise priority of overdue open work.
- `complete-schedule` / `overdue-schedules` — close a preventive
  schedule; list schedules past due.
- `receive-spare` / `issue-spare` / `return-spare` / `adjust-spare`
  — spare stock movements with a ledger; issuing charges the work
  order in the same transaction.
- `record-downtime` / `verify-downtime` — equipment downtime
  events and their verification.
- `low-stock` — spares at or below reorder point with suggested
  order quantity and cost.
- `availability-report` — exact availability bp by equipment.
- `overdue-work-orders` / `maintenance-report` — overdue work and
  the maintenance summary (cost, MTTR, compliance).

## Inbound quality commands

- `build-scorecard` / `publish-scorecard` — supplier scorecard from
  decided loads with exact contamination and acceptance bp;
  publishing supersedes the previous edition atomically.
- `start-audit` / `complete-audit` / `cancel-audit` — contamination
  audit lifecycle; completion is blocked by open critical findings.
- `raise-finding` / `acknowledge-finding` / `escalate-finding` /
  `correct-finding` / `verify-finding` / `close-finding` — finding
  lifecycle with atomic audit counts.
- `lodge-appeal` / `review-appeal` / `withdraw-appeal` /
  `decide-appeal` — rejection appeals inside a 28-day window;
  decisions persist exact reversal cents and bp.
- `create-sampling-plan` / `activate-sampling-plan` — tonnage-band
  sampling plans; activation retires the previous plan atomically.
- `schedule-sampling` / `assign-sample` / `collect-sample` /
  `verify-sample-event` / `waive-sample-event` /
  `sweep-missed-samples` — sampling event lifecycle.
- `supplier-quality` / `contamination-trend` /
  `published-scorecards` / `findings-summary` / `appeal-outcomes` /
  `sampling-compliance` — inbound quality reports.

## Logistics commands

- `quote-haulage` — exact haulage quote in integer cents from a
  carrier rate, minimum charge and fuel surcharge bp.
- `book-dispatch` — book a dispatch against shipment weight with
  carrier licence, insurance and rate-validity checks.
- `allocate-bale` — reserve a bale to a booking within capacity.
- `start-loading` / `dispatch-load` / `deliver-load` /
  `cancel-load` — dispatch lifecycle; dispatch is gated on carrier
  compliance, full load and export checklist completeness, and
  moves booking, shipment, bales and unit in one transaction.
- `export-checklist` / `prepare-export-doc` / `verify-export-doc`
  — export document checklist creation and verification with expiry.
- `logistics-report` — cost per tonne by carrier, month and
  destination, utilisation and overdue bookings.

## Safety commands

- `issue-permit` / `close-permit` / `expire-permits` — permit to
  work lifecycle with window checks and expiry sweep.
- `risk-score` / `assess-risk` / `approve-risk` — five-by-five risk
  scoring, recorded assessments and approval.
- `severity-score` — incident severity from consequence and exposure.
- `apply-lockout` / `release-lockout` — machine lockout/tagout.
- `create-incident-action` / `complete-incident-action` /
  `overdue-actions-sweep` / `resolve-incident` — corrective actions
  on incidents and gated incident resolution.
- `complete-inspection` / `conduct-drill` / `issue-ppe` /
  `complete-training` — inspections, drills, PPE issue and training
  results.
- `safety-report` — safety compliance summary.

## Lab commands

- `register-sample` / `seal-sample` / `dispatch-sample` /
  `receive-sample` / `report-sample` — chain of custody with date
  gates.
- `activate-spec-limit` / `schedule-test` / `start-test` /
  `record-result` / `verify-result` — spec limits and judged test
  results in exact bp/ppm.
- `issue-certificate` / `revoke-certificate` — quality certificates
  gated on verified non-fail results.
- `claim-valuation` / `open-claim` / `add-claim-evidence` /
  `verify-claim-evidence` / `review-claim` /
  `request-claim-evidence` / `decide-claim` / `settle-claim` —
  buyer claims priced by a marginal deduction schedule in cents.
- `record-calibration` / `verify-calibration` — calibration checks
  with computed verdicts.
- `lab-report` — turnaround, pass-rate and compliance report.

## Contract commands

- `score-tender` / `award-tender` — tender bid scoring and award.
- `activate-contract` / `contract-blockers` / `record-delivery` —
  contract activation gates and deliveries against contract lines.
- `sign-amendment` / `apply-amendment` — contract amendments.
- `complete-milestone` / `apply-price-review` — milestone settlement
  and index-linked price reviews.
- `sweep-contracts` / `contracts-report` — expiry sweep and the
  commitment and tender report.

## Energy commands

- `record-meter-reading` / `verify-meter-reading` — meter readings
  with rollover-aware consumption; only verified readings bill.
- `activate-tariff` — activate a utility tariff, retiring its
  predecessor.
- `reconcile-bill` / `approve-bill` / `pay-bill` — utility bill
  expected-vs-actual reconciliation in exact cents, then payment.
- `allocate-bill` / `void-allocations` — largest-remainder cost
  allocation across cost centres, summing exactly.
- `record-demand-event` — peak demand events for demand charges.
- `retire-certificate` / `sweep-certificates` /
  `certificate-remaining` — renewable certificate retirement and
  expiry.
- `post-carbon-entry` — carbon entries with per-tonne intensity.
- `replace-meter` — meter replacement without losing history.
- `evaluate-energy-target` — target outcome against verified
  consumption.
- `bill-variance` / `energy-report` — signed bill variance and the
  one-screen energy position.

## Finance commands

- `activate-budget` / `approve-budget` / `budget-blockers` —
  budget lifecycle and activation gates.
- `allocate-costs` — cost-centre allocation shares summing exactly.
- `post-accrual` / `reverse-accrual` — accrual posting and reversal.
- `submit-capex` / `approve-capex` / `reject-capex` /
  `start-capex` / `complete-capex` / `capitalise-capex` — capex
  approval gates by threshold through to capitalisation.
- `record-capex-spend` / `void-capex-spend` — spend against a
  capex project.
- `dispose-asset` / `run-depreciation` — fixed-asset disposal and
  straight-line depreciation exact to the cent.
- `apply-forecast-revision` / `forecast-rollup` — forecast
  revisions and roll-up.
- `finance-report` — budgets, capex, assets and accruals summary.

## Site services commands

- `generate-due-visits` — due service visits from a schedule,
  idempotently.
- `complete-visit` / `miss-visit` — scored visit completion and
  missed-visit service credits.
- `complete-patrol` — security patrol checkpoint coverage.
- `complete-facility-inspection` — scored facility inspections.
- `loan-key` / `return-key` / `report-key-lost` — site key copies
  out, back, or written off.
- `issue-uniform` / `return-uniform` — uniform stock movements.
- `sweep-services` / `services-report` — missed-visit sweep and
  the services position.

## Planning commands

- `freeze-plan` / `complete-plan` / `plan-blockers` — production
  plan lifecycle and feasibility gates.
- `plan-line-editable` — whether a plan line may still change.
- `record-actual` / `record-plan-actual` — actuals against plan
  lines with variance.
- `raise-variance-review` — variance reviews for out-of-band lines.
- `refresh-line-capacity` — line capacity from the calendar.
- `confirm-availability` — material availability confirmation.
- `reserve-capacity` / `sweep-reservations` — capacity
  reservations and their expiry.
- `approve-downtime-window` — planned downtime windows.
- `score-forecast` — forecast accuracy in exact basis points.
- `planning-report` — plan, capacity and variance summary.

## Procurement commands

- `submit-requisition` / `approve-requisition` /
  `convert-requisition` — requisition estimate, tier-gated approval
  and conversion to a priced draft order with its lines, atomically.
- `price-order` / `send-order` — order totals with tax rounded once
  on the subtotal, then dispatch to the supplier.
- `receive-goods` — goods receipt against order lines with
  over-receipt refusal and partial-fill status.
- `match-supplier-invoice` / `approve-supplier-invoice` — three-way
  match against received value within tolerance, then approval.
- `procurement-report` — open orders, overdue deliveries, pipeline,
  supplier spend, exceptions and invoice ageing.

## Fleet commands

- `receive-fuel-delivery` / `issue-fuel` — tank ullage and level
  checks, odometer monotonicity, fuel costed at last delivery price.
- `record-odometer` — odometer readings with distance since last.
- `complete-vehicle-inspection` / `complete-fleet-service` —
  scored inspections and services booking the next due service.
- `sweep-driver-checks` — licence checks expired by date.
- `fleet-report` — tank levels, consumption, services due, tyre and
  licence alerts.

## Warehouse commands

- `move-stock` — bay-to-bay, inbound or outbound stock movements
  with balance and capacity checks in one transaction.
- `survey-stockpile` — volume and density survey restating the
  estimated kilograms with signed variance.
- `reconcile-count` — count lines restate bay balances and signed
  variance in kilograms and cents.
- `release-quarantine-hold` — release held stock, or dispose of it
  out of its bay.
- `book-loading-slot` — slot bookings to capacity with overlap
  refusal on the same bay and day.
- `warehouse-report` — yard totals, bay utilisation, stockpile
  inventory, count variance, quarantine ageing and slot schedule.

## Fire prevention commands

- `record-alarm-test` / `service-extinguisher` /
  `sweep-extinguishers` — alarm tests, extinguisher servicing and
  the overdue sweep that restricts a zone.
- `raise-thermal-alarm` / `clear-thermal-alarm` — thermal camera
  alarms raised and cleared against a zone.
- `contain-hot-load` — hot load events contained and cooled.
- `complete-fire-watch` — fire watches completed with coverage.
- `set-zone-stock` — zone stock ceilings with the restriction
  guard.
- `fire-report` — zone risk, extinguisher due dates, hydrants,
  open alarms, hot loads and watch coverage.

## Packaging commands

- `receive-packaging-batch` / `issue-packaging` — packaging
  batches received and issued against stock.
- `reconcile-packaging-count` — counts restating batch balances.
- `use-labels` — label batches consumed against usage.
- `move-pallets` — pallet pool movements between locations.
- `record-wrap-check` — wrap checks with pass and fail bands.
- `credit-supplier-return` — supplier returns credited in cents.
- `packaging-report` — stock, usage, counts and returns summary.

## Collections commands

- `start-round` / `collect-stop` / `miss-stop` /
  `complete-round` — collection rounds and their stops.
- `complete-container-delivery` — container deliveries completed.
- `weigh-round` — round weighings against expected tonnage.
- `reschedule-missed` — missed collections rescheduled.
- `complete-crew-shift` — crew shifts completed with hours.
- `collect-service-point` — service points collected on a round.
- `collections-report` — rounds, stops, containers and misses.

## Compliance commands

- `issue-evidence-note` — evidence issued against an active
  accreditation, capped by its annual limit.
- `redeem-evidence` — evidence redeemed against a producer return
  line of the same material.
- `submit-producer-return` — return totals and shortfall stated
  at submission.
- `submit-regulatory-submission` — submission with lateness in
  whole days.
- `complete-regulator-visit` — visit outcome from its findings.
- `fulfil-obligation` — obligation fulfilment in basis points.
- `compliance-report` — accreditations, evidence balance,
  shortfalls, deadlines, obligations and open visit actions.
- `record-tank-reading` — tank level reading restating the tank.
- `record-dust-run` — dust suppression run drawing its tank down.
- `record-washdown` — washdown event drawing its tank down.
- `record-quality-test` — quality test restricting a failing
  source until a passing test lifts it.
- `refill-tank` — refill a tank from its source, past-capacity
  refused.
- `clean-tank` — empty, restamp and return a tank to service.
- `repair-leak` — repair an open leak with litres lost stated.
- `close-water-target` — close a target met or missed on actual.
- `water-report` — tanks, use by area, sources, open leaks,
  quality verdicts and targets.
- `accept-feedstock` — gate a batch on contamination and
  moisture: accept, quarantine or reject.
- `form-windrow` — form a windrow from accepted batches,
  consuming them in one transaction.
- `activate-windrow` — move a forming windrow to active.
- `record-turning` — turning with temperature compliance and
  any watering landed on the windrow weight.
- `start-curing` — active to curing at four weeks.
- `record-compost-quality` — quality test grading maturity; a
  pathogen failure returns a mature windrow to curing.
- `mature-windrow` — curing to mature at eight weeks.
- `record-screening` — screen a mature windrow into fine,
  oversize and reject with exact shares.
- `fill-digestate` — add digestate, past-capacity refused.
- `empty-digestate` — draw digestate down with solids stated.
- `record-biogas` — biogas reading with methane, energy and
  flare standing.
- `book-compost-dispatch` — price and book a dispatch against
  a screened windrow.
- `advance-compost-dispatch` — load, dispatch or deliver.
- `cancel-compost-dispatch` — cancel and restore windrow kg.
- `organics-report` — feedstock, windrows, turning compliance,
  screening, quality, digestate, biogas and dispatch by grade.
- `dispatch-disposal-load` — price and dispatch a residual load.
- `accept-disposal-load` — accept a load, filling its cell.
- `reject-disposal-load` — reject a dispatched load at the gate.
- `void-disposal-load` — void a load, returning its cell weight.
- `issue-diversion-credit` — issue a priced diversion credit.
- `redeem-diversion-credit` — redeem an issued credit in date.
- `expire-diversion-credit` — expire a credit past its date.
- `record-leachate-sample` — leachate sample; a fail caps the cell.
- `record-gas-flare-reading` — flare reading with its verdict.
- `close-diversion-target` — close a target met or missed.
- `cap-landfill-cell` — cap a cell, reporting final fill.
- `residual-report` — cells, disposal cost, credits, leachate and
  flare verdicts, targets.
- `record-carbon-activity` — activity priced by an active factor,
  kilograms of CO2e snapshotted with scope and category.
- `close-ghg-inventory` — close an inventory on SQL scope totals.
- `purchase-offset-credit` — buy credits at a per-tonne price.
- `retire-offsets` — retire credit kilograms against an inventory,
  past-balance and after-expiry refused.
- `void-offset-retirement` — void a retirement, restoring balance.
- `record-project-saving` — realised saving on a reduction
  project, completing it at its expected saving.
- `issue-verification` — verification opinion and discrepancy on a
  closed inventory; unqualified or qualified verifies it.
- `set-carbon-target` — reduction target with derived kilogram
  ceiling from base year and reduction share.
- `close-carbon-target` — close a target met or missed.
- `carbon-report` — scope totals, categories, facilities,
  inventories, offset portfolio and net, projects, targets,
  verification and factors.
- `receive-textile-lot` — lot against an active source;
  composition must sum to 10000 bp, net kilograms derived,
  past-limit lots recorded then rejected.
- `record-sorting-run` — sort a received lot into reuse, rag
  and fibre, with residue, yield and throughput.
- `void-sorting-run` — void a run and reopen its lot.
- `grade-garment-batch` — wearable garments graded and priced
  by wear-score band.
- `plan-rag-cutting` / `complete-rag-cutting` — rag order at a
  fixed price, completed on cut output with yield and waste.
- `press-fibre-bale` — bale priced by an active grade, purity
  band sharing the grade price.
- `set-textile-target` / `close-textile-target` — recovered
  kilogram target closed met or missed with attainment.
- `textiles-report` — lots by source, sorting yield, reuse by
  grade, rag orders, bales by grade and targets.
- `receive-cullet-lot` — receive a lot; colour mix must sum to
  the whole lot, contamination past the source limit rejects it.
- `run-colour-sort` — optical sort into a matching bunker, exact
  mass balance, yield and purity standing reported.
- `record-cullet-check` — contamination check against a furnace
  grade; a failing check rejects an accepted lot.
- `feed-furnace-batch` — draw a bunker into a furnace batch,
  grade must accept the bunker colour, stock never negative.
- `void-furnace-feed` — void a feed batch, returning its weight.
- `dispatch-cullet-shipment` — price and dispatch a shipment,
  contamination past the grade allowance deducted.
- `deliver-cullet-shipment` — mark a shipment delivered, final.
- `void-cullet-shipment` — void a dispatched shipment, returning
  its weight to the bunker.
- `close-glass-target` — close a recovery target met or missed,
  with attainment and kilogram shortfall.
- `glass-report` — bunker stock, sources, colour mix, sorter
  yield, checks, feed, shipments and targets.
- `accept-metal-lot` — gate and price a scrap lot on moisture
  and contamination, with its ferrous split.
- `record-magnet-run` — magnet separation into ferrous and
  non-ferrous with recovery against the expected ferrous.
- `record-eddy-run` — eddy-current recovery of the
  non-ferrous fraction, marking the lot processed.
- `activate-metal-grade` — activate a draft grade, pricing it
  from its metal and grade band when no rate was agreed.
- `complete-shear-order` — shear completion with yield, scrap
  and loss shares.
- `bale-metal` — book a metal bale with density checked
  against the shipping floor and total priced per kilogram.
- `advance-metal-bale` — reserve, ship or restore a bale.
- `close-metal-target` — close a target met or missed with
  attainment and shortfall.
- `metals-report` — lots by metal type, magnet and eddy
  recovery, shear yield, bales and open targets.
- `receive-plastic-bale` — gate and grade a plastic bale on
  contamination against its resin target.
- `record-contamination-sample` — sample a bale and record the
  contamination verdict.
- `record-wash-run` / `void-wash-run` — book or void a wash-line
  run with loss and yield.
- `produce-flake-batch` — book washed flake with dry weight and
  yield.
- `record-extrusion-run` — extrusion throughput and yield.
- `produce-pellet-lot` — pellet lot priced by purity band.
- `plan-plastic-shipment` / `dispatch-plastic-shipment` — plan
  and dispatch a pellet shipment.
- `plastics-report` — bales, wash, flake, extrusion, pellets
  and shipments.
- `receive-paper-bale` — gate a paper bale on moisture against
  its grade limits.
- `record-moisture-test` — moisture test recomputing dry weight.
- `charge-pulper-batch` / `void-pulper-batch` — charge or void
  a pulper batch.
- `run-repulp` — repulp a batch into fibre and rejects.
- `dispatch-paper-shipment` / `deliver-paper-shipment` /
  `void-paper-shipment` — shipment lifecycle priced by grade
  and moisture.
- `remove-reject-load` — remove a reject load for disposal.
- `paper-report` — bales, moisture, pulper, fibre, shipments
  and rejects.
- `accept-device-intake` — accept devices with recovery value.
- `complete-dismantle-batch` — complete dismantling, marking
  the intake dismantled.
- `book-circuit-board-lot` — board lot priced by grade less
  contamination.
- `classify-battery-lot` — hazard score and band; high and
  critical lots are quarantined.
- `book-cable-lot` — cable lot valued on metal content.
- `manifest-hazardous-component` — manifest hazardous parts
  for disposal.
- `dispatch-ewaste-shipment` — dispatch at positive net value.
- `issue-data-destruction-cert` — certify data destruction.
- `ewaste-report` — intakes, dismantling, boards, batteries,
  cables, hazardous, shipments and destruction.
- `receive-tyre-lot` — receive a tyre lot against an active
  tyre source.
- `shred-tyre-lot` — shred a received tyre lot.
- `produce-crumb-lot` — produce a crumb lot from shredding.
- `plan-rubber-shipment` / `dispatch-rubber-shipment` — plan
  and dispatch a rubber shipment.
- `set-tyre-target` / `assess-tyre-target` — set and assess a
  tyre recovery target.
- `tyres-report` — tyre lots, shredding, crumb, wire, fluff,
  shipments and targets.
- `receive-timber-lot` — receive a timber lot and judge it
  against its source.
- `record-contamination-check` — record a contamination check
  on a timber lot.
- `start-chip-batch` / `void-chip-batch` / `run-chip` — chip
  batch lifecycle.
- `dispatch-biomass-shipment` / `deliver-biomass-shipment` /
  `void-biomass-shipment` — biomass shipment lifecycle.
- `assess-timber-target` / `close-timber-target` — assess and
  close a timber recovery target.
- `timber-report` — timber lots, chipping, mulch, biomass
  shipments and targets.
- `accept-rdf-feedstock` — gate and value RDF feedstock on
  chlorine and moisture.
- `complete-rdf-batch` — complete an RDF batch with screened
  outputs.
- `book-rdf-bale` / `book-aggregate-lot` — book RDF bales and
  aggregate lots.
- `manifest-fines-lot` — manifest a fines lot for disposal.
- `issue-calorific-test` — issue a calorific test result.
- `dispatch-rdf-shipment` — dispatch an RDF shipment.
- `assess-rdf-target` — assess an RDF recovery target.
- `rdf-report` — feedstock, batches, bales, aggregates, fines,
  calorific tests, shipments and targets.

## Reports and administration

- `mass-balance` — inbound, baled and shipped kilograms by material.
- `equipment-due` — equipment past its service interval on a date.
- `status-counts` — record counts by status for one table
  (allowlisted table names only).
- `audit` — recent audit events and counts by action.
- `export` / `import` — JSON export and schema-validated import of
  all records; the audit log is preserved on import.
- `backup` — consistent SQLite backup via `VACUUM INTO`.
- `init` — create or migrate the database; prints applied versions.
- `health` — integrity, foreign-key and migration health check.
- `metrics` — Prometheus metrics text.
- `serve-health` — serve HTTP `/health`, `/ready` and `/metrics`
  probe endpoints (`--host`, `--port`; read-only, GET only).
