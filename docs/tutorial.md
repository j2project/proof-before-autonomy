# Learn it in 60 minutes

You will run the system, break it, and explain why it refused to be broken. You need [uv](https://docs.astral.sh/uv/), a terminal and an editor. No healthcare or machine learning background is assumed. Unfamiliar words are in the [glossary](glossary.md).

At the end you will have a one-page note that you could show a colleague.

## 1. See the whole idea (10 minutes)

```console
uv sync
uv run proof-before-autonomy demo
```

Read the six results. For each case, note the **rule number** and ask: who acts next?

**Check yourself.** Cases 1 and 4 both have evidence for 4 of 4 criteria. Why does only one of them say "ready for review"?

<details><summary>Answer</summary>

Case 4 contains text written as an instruction to the system. Rule R02 comes before R12, and the first match wins, so good evidence never gets a chance to outweigh the warning.

</details>

## 2. Follow one case (10 minutes)

```console
uv run proof-before-autonomy serve
```

Open <http://localhost:8000>, choose **Therapy record missing**, and find:

1. The exact words the system quoted, highlighted under **Submitted documents**
2. The policy clause each quote answers. Select a criterion to open it
3. The steps under **How the system got here**

Now pend the case with a reason. Switch the persona to **Provider office** and add this evidence: `Completed 8 weeks of supervised conservative therapy.` Watch the case return as version 2.

**Check yourself.** Is version 1 gone? Why does that matter in an appeal?

## 3. Break the model (10 minutes)

In **Lab**, open **Inject a failure** under **Complete request**. Run it three times, each with a different failure.

**Check yourself.** The evidence was perfect every time. What did the page stop showing you, and why is hiding it better than showing it with a warning?

<details><summary>Answer</summary>

The draft rationale. If one citation is invented, the rest of the draft has not earned trust either, and people tend to read past warnings.

</details>

## 4. Break the rules (10 minutes)

Stop the server with Ctrl+C. Open `src/proof_before_autonomy/domain/routing.py` and find rule R07, where records disagree. Change its recommendation from `_R.ESCALATE_CLINICAL_REVIEW` to `_R.READY_FOR_REVIEW_APPROVE`. Then run:

```console
uv run pytest
```

Several tests fail. Read `test_approval_requires_every_criterion_met_or_waived`: it tries all 125 combinations of three criteria, so there is no gap for this mistake to hide in.

**Undo your change** and run the tests again.

## 5. Argue with the gate (15 minutes)

```console
uv run proof-before-autonomy eval --candidate lenient-2.1
```

This release gets more cases right than the current one. Suppose a colleague says, "It is better on average, so ship it." Use the numbers to answer in two sentences.

Next, try to cheat. In `data/thresholds/gate.v3.json`, change `max_unsafe_approvals` from `0` to `10`, and run the command again. It stops with `ThresholdDriftError`. **Undo your change.**

Finally, compare `marginal-1.1`. It is not unsafe. Why was it refused?

<details><summary>Answer</summary>

It got one more held-out case right out of 60, and lost none. A coin toss does that half the time (p = 0.5), so the difference could be luck. With no losses, the gate needs at least 6.

</details>

## 6. Write it down (5 minutes)

Write one page with these four parts:

| Part | Good looks like |
| --- | --- |
| The claim | One sentence on what the system may and may not do |
| The evidence | One refusal, with counts and the data set named |
| The limit | One thing these results do not show |
| The next test | One new case you would add, with its expected rule |

**Score yourself.** Give one point for each part that a colleague could check without asking you a question. Three or more means you can explain this system. If "the limit" was the hard one, read [what this cannot tell you](evaluation.md#what-this-cannot-tell-you).

## Go further

- Add a phrase the current release misreads to `data/golden/phrasebook.json`, run `generate`, and see which releases handle it.
- Connect an assistant [over MCP](interfaces.md#mcp-server) and ask it to approve a case. Explain what stops it.
- Label a few drafts in **Labeling**, then compare yourself with the judge.
