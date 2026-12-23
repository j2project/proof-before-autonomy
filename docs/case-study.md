# Case study: the release that scored better and was refused

*Draft. A reference implementation on synthetic data. Not a deployment, and no results from real care.*

## The problem

Prior authorization asks a hard thing of software: read messy documents, apply a policy that changes over time, and leave the decision to a person. Many agent demonstrations show the happy path. This one shows the part that comes before trust: how the system behaves when the evidence is missing, the policy is old, a document is hostile, or a new release is worse in a way the average hides.

## The approach

1. **Take away the dangerous option.** The system has no value for "deny". That is a design decision, not a warning in a prompt.
2. **Let the model read, not decide.** It returns facts with quotes. Rules compare them with the policy.
3. **Make doubt visible.** The review page shows evidence, gaps and reasons in words, and preselects nothing.
4. **Make change harder than stopping.** A release needs a passing gate and two people. The emergency stop needs one.

## The refusal

A new release was better at reading clinical shorthand. On 120 golden cases it went from 109 correct to 113.

It also learned a bad habit. When two records disagreed, it picked the more favorable one. Correct handling of conflicting records fell from 20 of 20 to 14 of 20, and it proposed 6 approvals that it should not have. The gate refused it.

A second release read the same shorthand and kept reporting conflicts. It reached 119 of 120 with no unsafe proposals, and passed.

Both releases were built to test the gate, so this is a demonstration and not a discovery. The lesson is the method: look at slices, count unsafe results separately, and decide the rules before you see the score.

## What building it showed

- **Search was the wrong tool for finding the policy.** Two versions of a policy are nearly the same text. Without a date filter, outdated clauses showed up in the top three for all 26 test queries. Looking the version up by plan, service and date removed the problem.
- **The warning is not the wall.** One planted instruction slips past detection. The case is still routed safely, because document text cannot reach the routing step.
- **A first statistical check was too kind.** It accepted 4 gains in 60 cases, which chance produces 1 time in 16. An exact test [replaced it](adr/0014-exact-paired-test.md).
- **"No worse than today" is not a safety limit.** When a shared rule was broken on purpose, every release became equally unsafe and the gate saw no increase. The limit on unsafe approvals is now [zero, not relative](adr/0015-absolute-unsafe-approval-limit.md).
- **"No" is easy to lose.** An early version turned a form answer of "false" into the question's own text, which read as a yes. [Tests](../tests/test_guarantees.py) now attack each promise directly.

## What this does not show

- How a live language model would perform
- That reviewers decide better or faster with this screen. The [study](usability-study.md) is designed and has not been run
- Agreement between a judge and people. The reference labels are seeded, not human
- Compliance, certification or clinical safety

## Try to break it

The [tutorial](tutorial.md) takes about an hour and asks you to sabotage the rules, the model and the gate. Sources are in [references](references.md).
