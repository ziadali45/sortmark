# Security policy

Sortmark is a local-first command line tool. The database file and
the operating-system account that can read it are the trust
boundary: anyone with shell access to that account can read and
change every record. `--actor` is attribution for the audit log,
not authentication, and `--as-user` enforces role permissions for
the named active user but cannot stop a shell user from omitting
it. See `docs/security.md` for the full model.

## Reporting a vulnerability

Report suspected vulnerabilities privately to the maintainer
rather than opening a public issue. Include the command, the
database state needed to reproduce, and the observed output.
Reports about SQL injection, import validation bypass, status
machine bypass or audit-log tampering are in scope; "a local user
with shell access can edit the SQLite file" is the documented
model, not a vulnerability.

## Supported versions

Only the latest tagged release receives fixes.
