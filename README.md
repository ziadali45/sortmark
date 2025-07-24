# Sortmark

Materials recovery facility operations in a single Python CLI backed by
SQLite: inbound loads and weighbridge tickets, material catalogue,
sorting lines, bale production and grading, outbound shipments,
equipment and maintenance, incidents, mass-balance reporting,
integer-cent invoicing, people/shifts/gate control, residue and
environmental compliance, and buyer settlements and payments.

## Quick start

Dependencies are pinned in `uv.lock`; `uv sync` is the canonical
install (CI and the Docker image use it). A plain pip editable
install also works for development, but does not honour the lock.

```bash
uv sync --extra dev
.venv/bin/sortmark --db plant.db init
.venv/bin/sortmark --db plant.db facility add --code MRF1 --name "North Plant" --city Leeds
.venv/bin/sortmark --db plant.db material add --code PET --name "PET bottles" --category plastic
.venv/bin/sortmark --db plant.db health
```

Every command prints JSON. Money is always integer cents; weights are
integer kilograms unless a field name says otherwise.

Configuration is two optional environment variables (see
`.env.example`): `SORTMARK_DB` and `SORTMARK_ACTOR` set the defaults
for `--db` and `--actor`; flags win. `docker compose run --rm
sortmark health` runs the CLI in a container with the database on a
named volume.

## Commands

1749 leaf commands in total. Entity groups (each with `add`, `list`,
`show`, `update`, and `transition` where the entity has a status):
`facility`, `material`, `party`, `line`, `load`, `bale`, `shipment`,
`equipment`, `incident`, `sample`, `work-order`, `invoice`,
`movement`, `run`, `contract`, `role`, `user`, `shift`, `gate-pass`,
`vehicle`, `visitor`, `disposal-site`, `residue-load`,
`emission-reading`, `effluent-sample`, `noise-reading`,
`permit-condition`, `price-index`, `settlement`, `payment`,
`credit-note`, `rebate`, `deduction`, `maintenance-schedule`,
`spare-part`, `work-order-part`, `spare-movement`, `downtime-event`,
`supplier-scorecard`, `contamination-audit`, `audit-finding`,
`rejection-appeal`, `sampling-plan`, `sampling-event`, `carrier`,
`haulage-rate`, `transport-unit`, `dispatch-booking`, `booking-bale`,
`unit-movement`, `export-document`, `safety-permit`,
`incident-action`, `risk-assessment`, `hazard`, `ppe-issue`,
`lockout-tagout`, `safety-inspection`, `safety-drill`,
`safety-training`, `spec-limit`, `lab-sample`, `lab-test`,
`test-result`, `quality-certificate`, `calibration-check`,
`buyer-claim`, `claim-evidence`, `tender`, `tender-bid`,
`contract-line`, `contract-amendment`, `contract-milestone`,
`price-review`, `service-credit`, `energy-meter`, `meter-reading`,
`utility-tariff`, `utility-bill`, `energy-allocation`,
`demand-event`, `renewable-certificate`, `carbon-entry`,
`energy-target`, `cost-centre`, `budget`, `budget-line`, `accrual`,
`capex-project`, `capex-spend`, `fixed-asset`,
`depreciation-entry`, `forecast-revision`, `service-schedule`,
`service-visit`, `security-patrol`, `site-key`, `key-loan`,
`uniform-item`, `uniform-issue`, `facility-inspection`,
`production-plan`, `plan-line`, `line-capacity`,
`material-forecast`, `material-availability`,
`capacity-reservation`, `downtime-window-plan`,
`plan-variance-review`, `purchase-requisition`, `requisition-line`,
`purchase-order`, `purchase-order-line`, `goods-receipt`,
`receipt-line`, `supplier-invoice`, `invoice-match`, `fuel-tank`,
`fuel-delivery`, `fuel-issue`, `odometer-reading`,
`vehicle-inspection`, `tyre-record`, `fleet-service`,
`driver-check`, `storage-bay`, `stockpile`, `stockpile-survey`,
`inventory-count`, `count-line`, `quarantine-hold`, `bay-movement`,
`loading-slot`, `fire-zone`, `extinguisher`, `fire-alarm-test`,
`hydrant-check`, `thermal-camera`, `thermal-alarm`,
`hot-load-event`, `fire-watch`, `packaging-item`,
`packaging-batch`, `packaging-usage`, `pallet-pool`,
`label-batch`, `wrap-check`, `packaging-count`, `supplier-return`,
`collection-round`, `collection-stop`, `container-asset`,
`container-delivery`, `missed-collection`, `collection-crew`,
`round-weighing`, `service-point`, `accreditation`,
`evidence-note`, `producer-return`, `return-line`,
`regulatory-submission`, `permit-return`, `obligation`,
`regulator-visit`, `water-source`, `water-tank`, `tank-reading`,
`dust-suppression-run`, `washdown-event`, `water-quality-test`,
`leak-report`, `water-target`, `feedstock-batch`, `windrow`,
`windrow-turning`, `compost-screening`, `compost-quality-test`,
`digestate-tank`, `biogas-reading`, `compost-dispatch`,
`residual-stream`, `disposal-contractor`, `landfill-cell`,
`disposal-load`, `diversion-credit`, `leachate-sample`,
`gas-flare-reading`, `diversion-target`, `emission-factor`,
`ghg-inventory`, `carbon-activity`, `offset-credit`,
`offset-retirement`, `reduction-project`,
`verification-statement`, `carbon-target`, `textile-source`,
`textile-lot`, `fibre-grade`, `sorting-line-run`,
`garment-reuse-batch`, `rag-cutting-order`, `fibre-bale`,
`textile-target`, `cullet-source`, `cullet-lot`, `cullet-bunker`,
`colour-sort-run`, `cullet-check`, `furnace-feed-batch`,
`cullet-shipment`, `glass-target`, `metal-source`, `metal-lot`,
`magnet-separation-run`, `eddy-current-run`, `metal-grade`,
`shear-order`, `metal-bale`, `metal-target`, `resin-type`,
`plastic-bale`, `contamination-sample`, `wash-line-run`,
`flake-batch`, `extrusion-run`, `pellet-lot`, `plastic-shipment`,
`paper-grade`, `paper-bale`, `moisture-test`, `pulper-batch`,
`fibre-lot`, `repulp-run`, `paper-shipment`, `reject-load`,
`device-intake`, `dismantle-batch`, `circuit-board-lot`,
`battery-lot`, `cable-lot`, `hazardous-component`,
`ewaste-shipment`, `data-destruction-cert`, `tyre-source`,
`tyre-lot`, `shred-batch`, `crumb-lot`, `steel-wire-lot`,
`textile-fluff-lot`, `rubber-shipment`, `tyre-target`,
`timber-source`, `timber-lot`, `chip-batch`, `chip-lot`,
`mulch-lot`, `contamination-check`, `biomass-shipment`,
`timber-target`, `rdf-feedstock`, `rdf-batch`, `rdf-bale`,
`aggregate-lot`, `fines-lot`, `calorific-test`, `rdf-shipment`,
`rdf-target`.

Domain commands: `receive-load`, `process-load`, `grade-bale`,
`price-shipment`, `assign-role`, `revoke-role`, `authorize`,
`expire-passes`, `overdue-passes`, `overdue-visitors`, `diversion`,
`permit-due`, `receivables-ageing`, `settlements-report`,
`allocate-payment`, `build-settlement`, `invoice-shipment`,
`apply-credit-note`, `schedule-shift`, `check-in-vehicle`,
`check-out-vehicle`, `sign-in-visitor`, `sign-out-visitor`,
`issue-gate-pass`, `revoke-gate-pass`, `activate-user`,
`suspend-user`, `deactivate-user`, `plan-residue`,
`dispatch-residue`, `accept-residue`, `reject-residue`,
`record-emission`, `record-effluent`, `schedule-retest`,
`overdue-retests`, `headcount`, `mass-balance`,
`equipment-due`,
`status-counts`,
`audit`, `export`, `import`, `backup`, `init`, `health`, `metrics`,
`serve-health`,
`open-work-order`, `start-work-order`, `hold-work-order`,
`resume-work-order`, `cancel-work-order`, `complete-work-order`,
`generate-due-work`, `escalate-work-orders`, `complete-schedule`,
`overdue-schedules`, `receive-spare`, `issue-spare`, `return-spare`,
`adjust-spare`, `record-downtime`, `verify-downtime`, `low-stock`,
`availability-report`, `overdue-work-orders`, `maintenance-report`,
`build-scorecard`, `publish-scorecard`, `start-audit`,
`complete-audit`, `cancel-audit`, `raise-finding`,
`acknowledge-finding`, `escalate-finding`, `verify-finding`,
`correct-finding`, `close-finding`, `lodge-appeal`, `review-appeal`,
`withdraw-appeal`, `decide-appeal`, `create-sampling-plan`,
`activate-sampling-plan`, `schedule-sampling`, `assign-sample`,
`collect-sample`, `verify-sample-event`, `waive-sample-event`,
`sweep-missed-samples`, `supplier-quality`, `contamination-trend`,
`published-scorecards`, `findings-summary`, `appeal-outcomes`,
`sampling-compliance`, `quote-haulage`, `book-dispatch`,
`allocate-bale`, `start-loading`, `dispatch-load`, `deliver-load`,
`cancel-load`, `export-checklist`, `prepare-export-doc`,
`verify-export-doc`, `logistics-report`, `issue-permit`,
`close-permit`, `expire-permits`, `risk-score`, `assess-risk`,
`approve-risk`, `severity-score`, `apply-lockout`,
`release-lockout`, `create-incident-action`,
`complete-incident-action`, `overdue-actions-sweep`,
`resolve-incident`, `complete-inspection`, `conduct-drill`,
`issue-ppe`, `complete-training`, `safety-report`,
`register-sample`, `seal-sample`, `dispatch-sample`,
`receive-sample`, `report-sample`, `activate-spec-limit`,
`schedule-test`, `start-test`, `record-result`, `verify-result`,
`issue-certificate`, `revoke-certificate`, `claim-valuation`,
`open-claim`, `add-claim-evidence`, `verify-claim-evidence`,
`review-claim`, `request-claim-evidence`, `decide-claim`,
`settle-claim`, `record-calibration`, `verify-calibration`,
`lab-report`, `score-tender`, `award-tender`, `activate-contract`,
`contract-blockers`, `record-delivery`, `sign-amendment`,
`apply-amendment`, `complete-milestone`, `apply-price-review`,
`sweep-contracts`, `contracts-report`, `record-meter-reading`,
`verify-meter-reading`, `activate-tariff`, `reconcile-bill`,
`approve-bill`, `pay-bill`, `allocate-bill`, `record-demand-event`,
`retire-certificate`, `sweep-certificates`, `post-carbon-entry`,
`replace-meter`, `evaluate-energy-target`, `void-allocations`,
`bill-variance`, `certificate-remaining`, `energy-report`,
`activate-budget`, `approve-budget`, `budget-blockers`,
`allocate-costs`, `post-accrual`, `reverse-accrual`,
`approve-capex`, `reject-capex`, `submit-capex`, `start-capex`,
`complete-capex`, `capitalise-capex`, `record-capex-spend`,
`void-capex-spend`, `dispose-asset`, `run-depreciation`,
`apply-forecast-revision`, `forecast-rollup`, `finance-report`,
`generate-due-visits`, `complete-visit`, `miss-visit`,
`complete-patrol`, `complete-facility-inspection`, `loan-key`,
`return-key`, `report-key-lost`, `issue-uniform`,
`return-uniform`, `sweep-services`, `services-report`,
`approve-downtime-window`, `complete-plan`,
`confirm-availability`, `freeze-plan`, `plan-blockers`,
`plan-line-editable`, `raise-variance-review`, `record-actual`,
`record-plan-actual`, `refresh-line-capacity`, `reserve-capacity`,
`score-forecast`, `sweep-reservations`, `planning-report`,
`submit-requisition`, `approve-requisition`, `convert-requisition`,
`price-order`, `send-order`, `receive-goods`,
`match-supplier-invoice`, `approve-supplier-invoice`,
`procurement-report`, `receive-fuel-delivery`, `issue-fuel`,
`record-odometer`, `complete-vehicle-inspection`,
`complete-fleet-service`, `sweep-driver-checks`, `fleet-report`,
`move-stock`, `survey-stockpile`, `reconcile-count`,
`release-quarantine-hold`, `book-loading-slot`, `warehouse-report`,
`record-alarm-test`, `service-extinguisher`,
`sweep-extinguishers`, `raise-thermal-alarm`,
`clear-thermal-alarm`, `contain-hot-load`, `complete-fire-watch`,
`set-zone-stock`, `fire-report`, `receive-packaging-batch`,
`issue-packaging`, `reconcile-packaging-count`, `use-labels`,
`move-pallets`, `record-wrap-check`, `credit-supplier-return`,
`packaging-report`, `start-round`, `collect-stop`, `miss-stop`,
`complete-round`, `complete-container-delivery`, `weigh-round`,
`reschedule-missed`, `complete-crew-shift`,
`collect-service-point`, `collections-report`,
`issue-evidence-note`, `redeem-evidence`,
`submit-producer-return`, `submit-regulatory-submission`,
`complete-regulator-visit`, `fulfil-obligation`,
`compliance-report`, `record-tank-reading`, `record-dust-run`,
`record-washdown`, `record-quality-test`, `refill-tank`,
`clean-tank`, `repair-leak`, `close-water-target`,
`water-report`, `accept-feedstock`, `form-windrow`,
`activate-windrow`, `record-turning`, `start-curing`,
`record-compost-quality`, `mature-windrow`, `record-screening`,
`fill-digestate`, `empty-digestate`, `record-biogas`,
`book-compost-dispatch`, `advance-compost-dispatch`,
`cancel-compost-dispatch`, `organics-report`,
`dispatch-disposal-load`, `accept-disposal-load`,
`reject-disposal-load`, `void-disposal-load`,
`issue-diversion-credit`, `redeem-diversion-credit`,
`expire-diversion-credit`, `record-leachate-sample`,
`record-gas-flare-reading`, `close-diversion-target`,
`cap-landfill-cell`, `residual-report`,
`record-carbon-activity`, `close-ghg-inventory`,
`purchase-offset-credit`, `retire-offsets`,
`void-offset-retirement`, `record-project-saving`,
`issue-verification`, `set-carbon-target`, `close-carbon-target`,
`carbon-report`, `receive-textile-lot`, `record-sorting-run`,
`void-sorting-run`, `grade-garment-batch`, `plan-rag-cutting`,
`complete-rag-cutting`, `press-fibre-bale`, `set-textile-target`,
`close-textile-target`, `textiles-report`, `receive-cullet-lot`,
`run-colour-sort`, `record-cullet-check`, `feed-furnace-batch`,
`void-furnace-feed`, `dispatch-cullet-shipment`,
`deliver-cullet-shipment`, `void-cullet-shipment`,
`close-glass-target`, `glass-report`, `accept-metal-lot`,
`record-magnet-run`, `record-eddy-run`, `activate-metal-grade`,
`complete-shear-order`, `bale-metal`, `advance-metal-bale`,
`close-metal-target`, `metals-report`, `receive-plastic-bale`,
`record-contamination-sample`, `record-wash-run`, `void-wash-run`,
`produce-flake-batch`, `record-extrusion-run`, `produce-pellet-lot`,
`plan-plastic-shipment`, `dispatch-plastic-shipment`,
`plastics-report`, `receive-paper-bale`, `record-moisture-test`,
`charge-pulper-batch`, `void-pulper-batch`, `run-repulp`,
`dispatch-paper-shipment`, `deliver-paper-shipment`,
`void-paper-shipment`, `remove-reject-load`, `paper-report`,
`accept-device-intake`, `complete-dismantle-batch`,
`book-circuit-board-lot`, `classify-battery-lot`, `book-cable-lot`,
`manifest-hazardous-component`, `dispatch-ewaste-shipment`,
`issue-data-destruction-cert`, `ewaste-report`,
`receive-tyre-lot`, `shred-tyre-lot`, `produce-crumb-lot`,
`plan-rubber-shipment`, `dispatch-rubber-shipment`,
`set-tyre-target`, `assess-tyre-target`, `tyres-report`,
`receive-timber-lot`, `record-contamination-check`,
`start-chip-batch`, `void-chip-batch`, `run-chip`,
`dispatch-biomass-shipment`, `deliver-biomass-shipment`,
`void-biomass-shipment`, `assess-timber-target`,
`close-timber-target`, `timber-report`, `accept-rdf-feedstock`,
`complete-rdf-batch`, `book-rdf-bale`, `book-aggregate-lot`,
`manifest-fines-lot`, `issue-calorific-test`,
`dispatch-rdf-shipment`, `assess-rdf-target`, `rdf-report`.
See [docs/commands.md](docs/commands.md) for the full reference.

## Layout

- `src/sortmark/` — package source (store, record engine, domain, CLI)
- `tests/` — pytest suite with exact-value assertions
- `docs/` — architecture, data model, commands, security and
  operations notes

## Development

```bash
.venv/bin/python -m pytest
.venv/bin/ruff check src tests
.venv/bin/ruff format --check src tests
.venv/bin/mypy src
```

Releases are tag-driven: pushing a `vX.Y.Z` tag that matches the
package version runs the CI gates, builds the sdist/wheel,
publishes a GitHub release with them, and pushes the container
image to GHCR (`.github/workflows/release.yml`).

## Licence

MIT
