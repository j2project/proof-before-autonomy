# ADR-0008: SQLite first, PostgreSQL when there is a reason

- Status: Accepted
- Date: 2026-12-22

## Context

The demonstration has one user at a time. Setup effort is the main threat to anyone trying it.

## Decision

Use SQLite through SQLAlchemy, with one short write transaction per use case. Cases are append-only versions. Audit events are linked by hash, so an edited or deleted row is detectable.

## Consequences

- No database to install, and tests run in memory.
- One writer at a time. Move to PostgreSQL when more than one process must write.
- The hash chain detects tampering by someone who edits rows. It does not stop someone who can rebuild the whole chain. A real deployment would also copy events to separate write-once storage.
