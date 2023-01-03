# Commands

`sortmark` has 211 leaf commands. Every command prints JSON to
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
