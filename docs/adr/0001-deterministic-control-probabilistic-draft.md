# ADR-0001: Rules decide the route; the model only drafts

- Status: Accepted
- Date: 2026-12-22

## Context

A language model is good at reading varied text and poor at behaving the same way twice. Routing a prior-authorization case needs the opposite: the same evidence must lead to the same next step, and someone must be able to say which rule fired.

## Decision

The system has two planes. The model reads documents and returns typed facts with quotes. Deterministic code compares those facts with policy criteria, checks every quote and citation, and routes through an ordered rule table where the first match wins. Model prose is never an input to routing.

## Consequences

- An instruction hidden in a document can change a draft, but has no path to the outcome.
- Every recommendation names a rule, so it can be tested exhaustively and audited.
- Policies must be written as structured criteria. Free-text judgment ("medically reasonable") cannot be automated here, and goes to a clinician.

## Alternatives considered

- **Let the model route, with guardrails.** Rejected: a guardrail that usually works is not a control.
- **Rules only, no model.** Works for this synthetic text, but would not read real clinical notes.
