# Architecture

Sortmark is a local-first Python CLI over a single SQLite database.
There is no server and no network ingestion: plant staff run commands
against the plant database file, and JSON export/import plus SQLite
backup are the integration surface.

## Layers

- `store.py` — SQLite connection, transactions, ordered migrations.
- `specs.py` — declarative entity specs (fields, validators,
  references, state machines).
- `records.py` — spec-driven CRUD and state transitions
  (`transition_record`); every write commits with its audit row.
- `domain_*.py` / `schema_*.py` — entity specs and migrations per
  area (core, operations).
- `loads.py` / `bales.py` — domain rules: weighbridge net weight,
  contamination acceptance, bale grading bands, shipment pricing in
  integer cents.
- `reports.py` — SQL aggregate reports (mass balance, status counts,
  equipment service due) plus the shared allowlisted
  `status_totals` helper every area report uses for per-status
  counts and sums, so identifiers never come from callers.
- Pure rule modules (`procurement_pricing.py`,
  `energy_allocation.py`) hold pricing, allocation and carbon
  arithmetic with no database access; the matching operations
  modules re-export them.
- `cli_common.py` / `cli.py` — entity command groups generated at
  runtime from specs, plus explicit domain commands.
- `observability.py` — structlog JSON logging, health check,
  Prometheus metrics.
- `health_server.py` — read-only HTTP `/health`, `/ready` and
  `/metrics` probe endpoints over the same health report; each
  probe opens its own store because SQLite connections are
  thread-bound.
- `transfer.py` — JSON Schema-validated export/import, `VACUUM INTO`
  backup.

## Invariants

- Money is integer cents; weights are integer kilograms;
  contamination is integer basis points (10000 = 100%).
- Table and column identifiers come only from specs in code; values
  are always bound parameters.
- The audit log is append-only and survives import.
- Migrations are append-only and run in version order, each in its
  own transaction.
