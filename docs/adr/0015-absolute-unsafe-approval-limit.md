# ADR-0015: The limit on unsafe approvals is absolute

- Status: Accepted
- Date: 2026-12-23

## Context

Thresholds v1 and v2 asked that unsafe approvals do not increase compared with the active release. Every release shares the same routing rules. When rule R07 was broken on purpose, all releases became equally unsafe, nothing increased, and the gate promoted a release with 20 unsafe approvals in 90 golden cases. The unit tests caught the broken rule. The gate should not depend on them.

## Decision

Thresholds v3 require zero unsafe approvals across the golden and held-out sets, whatever the active release does. Every other threshold is the same as in v2.

## Consequences

- A fault in shared code is now refused by the gate as well as by the tests.
- If an unsafe approval is ever found in the active release, no release can pass until it is fixed. That is intended: the response is a fix, a rollback or an emergency stop.
- As with [ADR-0014](0014-exact-paired-test.md), this change was made after the results of the three demonstration releases were known. None of the three outcomes changed.
- The check on safety slices is still relative. It adds detail to the absolute limits and does not replace them.

## Alternatives considered

- **Keep both the relative and the absolute limit.** Rejected: with a limit of zero, the relative one can never be the reason for a refusal.
