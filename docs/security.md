# Security model

Sortmark is a local CLI: whoever can run it against a database file
can read and write that file. There is no network listener, no
credential store, and no multi-tenant boundary to enforce.

- The `--actor` flag is attribution for the audit log, not
  authentication. Treat the database file and its backups as the
  security boundary and protect them with filesystem permissions.
- All SQL values are bound parameters. Table and column names come
  only from entity specs defined in code, never from caller input;
  report table names are checked against an allowlist.
- Import payloads are validated with JSON Schema before any write,
  unknown tables are rejected, and the whole import runs in one
  transaction with a foreign-key check afterwards.
- Dependencies are pinned exactly in `uv.lock`; CI runs `pip-audit`.
- No secrets are stored in the database or the repository.
