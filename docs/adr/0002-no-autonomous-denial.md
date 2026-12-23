# ADR-0002: The system has no way to say "deny"

- Status: Accepted
- Date: 2026-12-22

## Context

A wrongful denial can delay care. "The system should not deny" is a policy, and policies get missed in refactors, prompts and configuration.

## Decision

`Recommendation` has no denial member. Denial exists only in `Decision`, the type for human decisions, and only the medical director may record one. A denial must name the criteria behind it.

## Consequences

- No bug, prompt or model change can produce a denial, because the value does not exist.
- An unmet criterion escalates to a clinician (rule R08), which costs reviewer time.
- The same type is used by the API, the MCP server and the evaluation harness, so the guarantee holds everywhere.

## Alternatives considered

- **Allow a denial recommendation behind a flag.** Rejected: a flag can be switched on.
