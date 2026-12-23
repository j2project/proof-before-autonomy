# ADR-0016: Open what needs attention, fold what is settled

- Status: Accepted
- Date: 2026-12-23

## Context

The case page showed every criterion, clause, document, letter, version and trace step at once. A reviewer had to search for the one thing in question, and the decision form was far from it. Folding detail makes the page easier to scan. It can also hide evidence, which is the risk [ADR-0007](0007-evidence-first-review.md) set out to avoid.

## Decision

- The proposal, its reason and any unsettled criterion are always open.
- A settled criterion folds to one line, and that line still shows the exact quote.
- Documents, rationale, versions and trace fold behind headings with a count.
- Documents start open when they contain a planted instruction, or when no criteria were assessed.
- Fields that apply only to some answers appear with that answer. The server checks the rules either way.
- Each screen has at most one filled button.

## Consequences

- In the guided case with a missing record, the page shows 205 words at first instead of 437, and is 1,660 pixels tall instead of 3,008 (1280-pixel window). The decision form stays in view while the reviewer scrolls.
- Reading a full document takes one more click. A link from any quote opens the document for you.
- Folding uses the native `details` element, so it works with a keyboard and without JavaScript.
- Whether people decide better this way is untested. The [study protocol](../usability-study.md) should compare it.

## Alternatives considered

- **Tabs.** Rejected: they hide the evidence while the reviewer is deciding.
- **Fold settled criteria completely.** Rejected: a row that says only "Met" asks for trust without showing why.
