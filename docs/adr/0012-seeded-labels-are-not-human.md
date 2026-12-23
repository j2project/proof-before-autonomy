# ADR-0012: Seeded reference labels are never shown as human

- Status: Accepted
- Date: 2026-12-23

## Context

Checking an automated judge needs reference labels from people. This release has draft labels that were written along with the example items. Showing agreement with them as if a person had judged each item would be false.

## Decision

Every report starts with a provenance line. Seeded labels always read "seeded, not human". The report switches to human labels only when all 40 items have one from a named person, and it never mixes the two. The labeling tool hides the judge's verdict and the seeded label until the person has answered. Label edits are kept as versions. The gate does not use calibration results.

## Consequences

- The published numbers show that the calculation works. They are not evidence about a judge.
- The judge verdicts in this release are also written examples, not output from a live judge. Human labels alone will not change that. Replacing the verdict file with real judge output is a separate step, listed in the [backlog](../backlog.md).
- One labeler gives no measure of agreement between people.
