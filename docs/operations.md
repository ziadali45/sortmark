# Operations

## Daily flow

1. Weigh inbound vehicles and record each load with `receive-load`;
   contamination above the material reject threshold rejects the load.
2. Run sorting lines; record each shift as a `run` with input, output
   and residue kilograms, then check `mass-balance`.
3. Bale output, `grade-bale` each bale, reserve and ship against
   buyer contracts; `price-shipment` values the shipment in cents.
4. Invoice from the shipment total plus tax; track `draft -> issued
   -> paid`.
5. Watch `equipment-due` for service intervals and keep work orders
   moving; log incidents with severity.

## Backup and recovery

- `sortmark --db plant.db backup plant-YYYYMMDD.db` writes a
  consistent SQLite backup via `VACUUM INTO`.
- `export`/`import` move records as JSON between databases; the
  audit log is preserved on import and never overwritten.
- `health` verifies integrity, foreign keys and migration state.

## Monitoring

- Structured JSON logs go to stderr.
- `metrics` prints Prometheus text (command counts, durations,
  records created) for scraping by a local exporter or cron job.
