# Contributing

Sortmark is a local-first Python CLI over SQLite. Contributions
should keep it that way: no server, no network ingestion, no float
money, no schema change without a migration.

## Setup

```bash
uv sync --extra dev
.venv/bin/python -m pytest
```

`uv sync` is the canonical install: CI and the Docker image use
the pinned `uv.lock`. A pip editable install
(`pip install -e ".[dev]"`) also works but ignores the lock.
Dependencies are pinned exactly in `pyproject.toml` and `uv.lock`.
If you change a dependency, regenerate the lockfile with `uv lock`
and commit it in its own commit.

## Adding an entity

1. Add the table in a new migration in the matching `schema_*.py`
   module. Migrations are append-only and versioned globally; never
   edit a migration that has shipped.
2. Declare the entity spec in the matching `domain_*.py` module
   using the shared builders in `spec_helpers.py` (`code_field`,
   `ref_field`, `kg_field`, `cents_field`, `bp_field`,
   `choice_field`, `status_field`, and friends). The record engine
   and CLI groups are driven from the spec, so a new entity needs
   no CRUD or CLI code of its own.
3. Register the spec in the module's `register_*` function and wire
   new modules in `app.py`.
4. Domain rules that are more than CRUD (pricing, acceptance,
   grading, allocation) go in a named logic module with exact-value
   tests. Reports aggregate in SQL; do not load whole tables into
   Python to count them.

## Rules that keep the codebase honest

- Money is integer cents, weights integer kilograms, percentages
  integer basis points. Rounding happens once, half-up, at the
  level the domain defines (invoice, settlement, shipment).
- Every write goes through the record engine or a domain function
  that writes its audit row in the same transaction.
- SQL values are always bound parameters. Table and column names
  come only from specs in code; anything caller-supplied that names
  a table is checked against an allowlist first.
- Errors are typed (`ValidationError`, `NotFoundError`,
  `ConflictError`, `TransitionError`) and print as JSON with exit
  code 1. No bare `assert` in `src/`.
- Tests assert exact values, not shapes. A test that only checks a
  result is truthy or a list is non-empty does not count as
  coverage of a calculation.

## Checks

```bash
.venv/bin/python -m pytest
.venv/bin/ruff check src tests
.venv/bin/ruff format --check src tests
.venv/bin/mypy src
```

All four must pass. CI also runs `pip-audit` against the pinned
dependencies and builds the Docker image. An `.editorconfig`
pins whitespace conventions, and `.pre-commit-config.yaml`
mirrors the lint/format/type gates locally
(`pre-commit install` once).

## Commits

Small, logical, green commits at real seams: schema, domain spec,
logic, CLI wiring, tests and docs separately where those are real
boundaries. Conventional commit messages (`feat:`, `fix:`,
`refactor:`, `test:`, `docs:`, `chore:`, `ci:`).
