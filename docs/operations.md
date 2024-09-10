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
6. Generate preventive work with `generate-due-work`, issue spares
   against work orders, and watch `low-stock` and
   `availability-report`.
7. Publish supplier scorecards, work audit findings to closure,
   decide rejection appeals inside their window, and keep sampling
   events collected and verified.
8. Book dispatches against compliant carriers, allocate bales,
   complete the export checklist, then dispatch and deliver; watch
   `logistics-report` for cost per tonne.
9. Dispatch residual loads with `dispatch-disposal-load` so gate
   fee, haul, landfill tax and any contamination surcharge are
   priced before the vehicle leaves; `accept-disposal-load` at the
   gate fills the named landfill cell, `reject-disposal-load`
   leaves it untouched, and `void-disposal-load` is the correction
   path that returns an accepted load's weight to the cell.
10. Issue diversion credits for diverted weight, redeem them inside
    their expiry window, and expire the rest; close each
    `diversion-target` on its actuals so a miss carries its
    shortfall in kilograms.
11. Record leachate samples and gas flare readings per cell. A
    failing leachate sample caps the cell automatically, so treat a
    `capping` cell as closed to new loads until the failure is
    dealt with. Watch `residual-report` for remaining cell
    capacity, disposal cost by contractor and stream, outstanding
    credit value and verdict counts.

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
- `health` exits non-zero when integrity or foreign-key checks
  fail; the Docker image and compose service use it as their
  healthcheck.
- `serve-health --host 127.0.0.1 --port 8080` serves read-only
  HTTP probes for orchestrators: `GET /health` (200 only when
  integrity and foreign keys are clean, else 503), `GET /ready`
  (same gate, migration state included) and `GET /metrics`
  (Prometheus text). Unknown paths return 404, non-GET methods
  405; no record data is exposed and nothing is written.
- Unhandled exceptions are reported to Sentry when `SENTRY_DSN`
  is set (see `.env.example`); typed domain errors are logged
  with their stable code and never reported.
