# ADR-0014: The held-out gain is judged with an exact paired test

- Status: Accepted
- Date: 2026-12-23

## Context

Thresholds v1 resampled the paired differences (a percentile bootstrap) and asked for an interval above zero. With few cases that changed, this is too lenient. A release that gained 4 cases of 60 and lost none passed, yet 4 gains in a row happen by chance 1 time in 16.

## Decision

Thresholds v2 replace the bootstrap with the exact one-sided McNemar test. Only cases where the two releases differ carry information. If neither release is better, each such case is a fair coin toss, so the probability of a result at least this good can be calculated exactly. It must be 0.025 or less, which is the same one-sided error rate that the 95% interval was meant to give.

Every other threshold is unchanged. The v1 file and its hash stay in the registry.

## Consequences

- With no losses, at least 6 gained cases are needed. 5 give p = 0.031 and are refused.
- There is no random seed and no resampling, so the result can be checked by hand.
- **This change was made after the results of the three demonstration releases were known.** None of the three outcomes changed. It makes the gate stricter for releases with few changed cases.
- The test covers chance in these cases only. It does not make the held-out set more representative.

## Alternatives considered

- **Keep the bootstrap with a wider interval.** Rejected: the error rate would still be approximate where the sample is smallest.
- **McNemar's chi-squared approximation.** Rejected: it is unreliable below about 25 changed cases.
