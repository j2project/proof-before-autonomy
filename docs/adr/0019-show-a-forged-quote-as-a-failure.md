# ADR-0019: Show a forged quote as a failure

- Status: Accepted
- Date: 2026-12-27

## Context

When a quote is not in the document it names, the draft is thrown away and rule R06 makes the system abstain, unless an earlier rule has already sent the case to a person. That worked. The case page still listed the criterion as Met, in green, with the forged words beside it. A reviewer in a hurry could have believed the mark and missed the message above it.

## Decision

Check each quote again when the page is drawn. If one is not in its document, that criterion is shown as "Quote not found". It is open, it comes first, and it tells the reviewer which document to read. The forged words appear only in the technical record at the bottom of the page.

## Consequences

- Routing, rules, thresholds, policies and case sets are unchanged. Every evaluation result is the same as before.
- The stored outcome is unchanged too, so the JSON record and the appeal packet still show exactly what the system produced. They still say MET for that criterion. Changing that needs a new rules version and is in the [backlog](../backlog.md).
- Criteria whose quotes pass the check are still shown as Met. If only one of a criterion's quotes is forged, the real ones stay on the page.

## Alternatives considered

- **Hide all criteria after a failed check.** Rejected: the other quotes are real, and they save the reviewer time.
- **Change the stored result.** Not in this release, because it changes what the interfaces return.
