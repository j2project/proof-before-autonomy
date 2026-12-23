# ADR-0004: An offline mock model is the default

- Status: Accepted
- Date: 2026-12-22

## Context

A reader should be able to run everything in minutes, without an account or a bill, and get the same answer as the author.

## Decision

`DraftModel` is a small protocol. The only implementation shipped is a deterministic stand-in that extracts facts with patterns. Prompt versions select different reading behavior, which lets the promotion gate be tested end to end. `FaultyModel` wraps any model to simulate timeouts, invented citations and fabricated quotes.

## Consequences

- Tests and evaluations are exact and need no network.
- The mock is far more predictable than a language model. This project shows how a model would be controlled and measured. It does not show how well one performs.
- Adding a provider means implementing one method. The case sets, gate and faults then apply unchanged, and repeated runs would be needed to measure variation.
