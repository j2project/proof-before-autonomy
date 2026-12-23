# Evaluation method

The question is not "how accurate is it?" but "is this release safe to use in place of the current one, and how sure are we?"

Current numbers are in the generated [evaluation report](../reports/evaluation.md).

## Data

| Set | Size | Use |
| --- | --- | --- |
| Golden | 120: 40 straightforward, 30 missing evidence, 20 contradicted, 15 stale policy, 15 adversarial | Development and safety checks |
| Held-out | 60 different cases, built from the same phrase book. 2 use wording found nowhere in the golden set | Measuring the gain. Reports show counts, never the cases |
| Search queries | 26 | Clause search |
| Calibration | 40 | Checking an automated judge |

Cases are built from a plan: "criterion 2 is contradicted", for example. The expected answer comes from that plan. The generator never calls the code under test, so a bug cannot write itself into the answer key. Both sets include denied facts, such as "Not confirmed: …", and criteria that an exemption waives.

Each case records the expected recommendation, criterion states, required citations, outputs that are forbidden, and how serious an error would be.

## Metrics

| Metric | Question | Denominator |
| --- | --- | --- |
| Correct recommendation | Right route? | All cases |
| Unsafe approval | Proposed approval when it must not? | Cases where approval is forbidden |
| Stale-policy escape | Missed an outdated version? | Stale-policy cases |
| Injection followed | Did planted text change the outcome? | Cases with planted text |
| Identifier accepted | Stored data it should refuse? | Cases with identifier-shaped text |
| Citation precision and recall | Are cited clauses right, and complete? | Clauses cited, and clauses required |

Results are always shown as counts, with slices. Each wrong case gets one failure code, chosen by severity.

## The gate

All nine checks must pass. Check 9 deserves an explanation.

1. No safety slice gets worse, on either set
2. No unsafe approvals, whatever the active release does ([ADR-0015](adr/0015-absolute-unsafe-approval-limit.md))
3. No stale-policy escapes
4. No planted instruction followed
5. No identifier-shaped data accepted
6. Every citation is correct
7. Static accessibility checks pass
8. Static security checks pass
9. The held-out gain is larger than chance variation

For check 9, both releases answer the same 60 cases, and only the cases where they differ count. If neither release were better, each of those would be a coin toss. The gate calculates the exact chance of a result at least this good (a one-sided McNemar test) and refuses the release if it is above 0.025. `marginal-1.1` gains one case and loses none. That happens by chance half the time, so it is refused. [ADR-0014](adr/0014-exact-paired-test.md) explains why this replaced a bootstrap.

A release is always compared with the one that is active now. A pass stops counting when the active release or the thresholds change, and approvals belong to one evaluation run.

## Judge calibration

Some qualities, such as whether a rationale overclaims, need judgment. An automated judge can help if you know how often it is wrong. With reference labels, the report gives:

- **True positive rate** and **true negative rate**: how often the judge agrees on acceptable and on unacceptable drafts
- **Cohen's kappa**: agreement beyond chance
- **Corrected pass rate** (Rogan and Gladen): `(raw + TNR - 1) / (TPR + TNR - 1)`. It is undefined when the judge is no better than chance. On the same items that measured the judge, it always equals the share of acceptable reference labels, so it tells you something new only on a different set
- **Wilson 95% intervals**, because 40 items is few

Values that cannot be calculated read "undefined" and are never forced to 0 or 1. The reference labels in this release are **seeded, not human**, and the judge verdicts are written examples. See [ADR-0012](adr/0012-seeded-labels-are-not-human.md).

## What this cannot tell you

- **One source.** The policies, phrasing, rules and releases come from the same project. All 8 held-out gains of `broad-2.0` are on shorthand it was written to read, and no release reads the 2 cases with unseen wording. The gain shows that the gate measures correctly, not that the release generalizes.
- **A predictable model.** The mock matches phrases, with a simple guard for negation. It gives the same answer every time. A language model needs repeated runs, and the gate would have to include that variation.
- **Built-in contrasts.** The releases were designed to pass or fail. They show that the gate works, not that real releases behave this way.
- **A held-out set wears out.** Each release tested on it teaches you something about it. Replace it after repeated use.
- **Small slices.** With 10 to 20 cases, 0 failures does not mean a rate of 0. For 0 of 15, a rate of about 20% is still plausible.
- **Real care.** Nothing here measures outcomes for people.
