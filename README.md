# Sortmark

Materials recovery facility operations in a single Python CLI backed by
SQLite: inbound loads and weighbridge tickets, material catalogue,
sorting lines, bale production and grading, outbound shipments,
equipment and maintenance, incidents, mass-balance reporting, and
integer-cent invoicing.

## Quick start

```bash
python -m venv .venv
.venv/bin/pip install -e ".[dev]"
sortmark --db plant.db init
sortmark --db plant.db facility add --code MRF1 --name "North Plant" --city Leeds
sortmark --db plant.db material add --code PET --name "PET bottles" --category plastic
sortmark --db plant.db health
```

Every command prints JSON. Money is always integer cents; weights are
integer kilograms unless a field name says otherwise.

## Layout

- `src/sortmark/` — package source (store, record engine, domain, CLI)
- `tests/` — pytest suite with exact-value assertions
- `docs/` — architecture, security and operations notes

## Development

```bash
.venv/bin/python -m pytest
.venv/bin/ruff check src tests
.venv/bin/ruff format --check src tests
.venv/bin/mypy src
```

## Licence

MIT
