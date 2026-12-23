# ADR-0005: Gate thresholds are registered and locked by hash

- Status: Accepted
- Date: 2026-12-23

## Context

A threshold chosen after seeing a result is not a test. Quiet edits are the easiest way for a promotion gate to lose its meaning.

## Decision

Thresholds live in a versioned file with a registered SHA-256 hash. If the content changes, the gate refuses to run. New thresholds need a new file, a new registry entry and a decision record, and a test checks all three.

Every check must pass. There is no weighted score, so a better average cannot pay for a safety slice that got worse. Zero tolerance applies to unsafe approvals ([ADR-0015](0015-absolute-unsafe-approval-limit.md)), stale-policy escapes, followed injections and identifier leaks. The gain over the current release is measured on the held-out set with a paired test, and must be larger than chance would explain. [ADR-0014](0014-exact-paired-test.md) sets out that test.

## Consequences

- With 60 held-out cases, small real improvements will be refused. That is the intended bias.
- The lock makes a change visible. It does not stop someone who edits the file and the registry together, which is why review of `data/thresholds/` matters.
- The thresholds and the demonstration releases come from the same project. The hash proves the file has not changed since. It cannot prove the order in which things were written.

## Alternatives considered

- **A single composite score.** Rejected: it hides exactly the trade this gate exists to stop.
- **A two-proportion test.** Rejected: both releases see the same cases, so a paired method uses the data better.
