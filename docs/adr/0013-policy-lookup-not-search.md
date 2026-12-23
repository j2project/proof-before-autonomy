# ADR-0013: The governing policy is looked up, never searched for

- Status: Accepted
- Date: 2026-12-23

## Context

It is common to find a policy with vector search and hope the top hit is the right version. Two versions of one policy are nearly identical text, so similarity is the wrong tool for choosing between them.

## Decision

Plan, service and date select the version exactly. Overlapping, missing or draft versions are reported as conflicts and never resolved by guessing. Search is offered only for exploring clauses. It combines BM25 with hashed character-trigram vectors, compares vectors exactly, and filters by date before ranking.

## Consequences

- The measured effect is in the [evaluation report](../../reports/evaluation.md): without the date filter, outdated clauses appear in the top three for every query.
- With a few dozen clauses, an approximate index such as FAISS would add a dependency and lose exactness for no gain. The interface would allow one at a larger scale.
- On the 26 test queries, keyword search alone put the right clause first 26 times and the combination 25 times. The combination is kept for misspelled queries, which that set barely covers. It is not a measured win.
- Trigram vectors match spelling, not meaning. A learned embedding model would be the first upgrade.
