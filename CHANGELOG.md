# Changelog

All notable changes to Sortmark are recorded here. The format follows
Keep a Changelog; versions follow semantic versioning.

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
