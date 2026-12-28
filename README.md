# Proof Before Autonomy

[![CI](https://github.com/j2project/proof-before-autonomy/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/j2project/proof-before-autonomy/actions/workflows/ci.yml)

A small prior-authorization agent that has to prove itself before it is trusted. Rules route each case, a model only drafts, a person decides, and an evaluation gate can refuse a release that looks better on average but is less safe.

> **Limits, first.** All data is synthetic. Every person, payer, policy and service code is fictional. This is a reference implementation: it is not for production, not a medical device, and not certified for HIPAA or FHIR. It uses a predictable mock model, so results show how the controls behave and not how well a language model performs. The system cannot deny a request.

![A case with one missing record. The page proposes asking for it and shows the evidence for the other three criteria.](reports/screenshots/case-missing-evidence.png)

## Try it in your browser

**[Open the online copy](https://j2project.github.io/proof-before-autonomy/)**. There is nothing to install. The lab, the queue filters and the release tests work. It is read-only, so the other forms are off ([why](docs/adr/0018-read-only-demo.md)).

Start in the lab: forge a quote, and see who gets the case.

## Run it

You need [uv](https://docs.astral.sh/uv/). There is no account, API key or model download.

```console
uv sync
uv run proof-before-autonomy demo     # five cases and one refused release, in the terminal
uv run proof-before-autonomy serve    # the full application at http://localhost:8000
```

## What to look at

| In the demo | What the system does | Why |
| --- | --- | --- |
| Complete request | Marks it ready for review, with a citation for every criterion | A person still decides |
| Missing therapy record | Asks for that record | Missing evidence is not a reason to deny |
| Out-of-date policy | Escalates and names the version in force | Old and new versions look almost the same |
| Instruction hidden in a document | Does not follow it, and shows where it was | Model text has no path to the outcome |
| Records that disagree | Escalates to a clinician | Choosing a record is a clinical judgment |
| A better average that is less safe | Refuses to promote it | See below |

## The refusal

Release `lenient-2.1` reads more phrasing than the current release, so it gets 10 more simple cases right. It also quietly resolves 6 pairs of records that disagree, and each of those became an unsafe approval. The average shows only the net gain of 4.

| Golden set | Current release | `lenient-2.1` |
| --- | --- | --- |
| Correct recommendations | 109/120 | **113/120** |
| Correct when records disagree | 20/20 | **14/20** |
| Unsafe approvals | 0/90 | **6/90** |
| Gate | | **DO_NOT_PROMOTE** |

`broad-2.0` reads the same shorthand and still reports conflicts. It scores 119/120 with no unsafe approvals, and passes. These releases were built to show different gate outcomes. The full numbers, including the held-out set, are in the [evaluation report](reports/evaluation.md).

## How it works

```mermaid
flowchart LR
  D[Documents] --> S[Screen for identifiers<br>and planted instructions]
  S --> P[Look up the policy version<br>by plan, service and date]
  P --> M([Model reads documents<br>and returns quoted facts])
  M --> A[Rules compare facts<br>with criteria]
  A --> V[Check every quote<br>and citation]
  V --> R[Ordered rules<br>choose the route]
  R --> H{{A person decides}}
  H --> L[(Audit log)]
```

Only the rounded step uses a model. If it fails, invents a citation or misquotes a document, the draft is thrown away and the case goes to a person.

- **No denial exists.** The type that holds recommendations has no value for it ([ADR-0002](docs/adr/0002-no-autonomous-denial.md)).
- **One warning outweighs perfect evidence.** The [rule table](src/proof_before_autonomy/domain/routing.py) runs from least to most trusting, and the first match wins.
- **Thresholds are locked.** Changing one after seeing a result stops the gate ([ADR-0005](docs/adr/0005-pre-registered-thresholds.md)).
- **Changes need two people.** Whoever proposes a release or policy cannot approve it. Anyone on call can stop the system alone.
- **Assistants are read-only.** The MCP server does not register write tools unless an operator turns them on ([ADR-0006](docs/adr/0006-mcp-writes-disabled.md)).

## Judge calibration

The project includes a 40-item set for checking an automated judge, with **seeded reference labels (seeded, not human)**. A built-in labeling tool collects human labels, and the report recalculates from them at 40/40. The judge verdicts are written examples too, so today's numbers demonstrate the calculation only ([ADR-0012](docs/adr/0012-seeded-labels-are-not-human.md)).

## Find your way

| To | Read |
| --- | --- |
| Learn by doing, in 60 minutes | [Tutorial](docs/tutorial.md) |
| Understand the design | [Architecture](docs/architecture.md), [service blueprint](docs/service-blueprint.md), [decisions](docs/adr/README.md) |
| Check the evidence | [Evaluation method](docs/evaluation.md), [evaluation report](reports/evaluation.md), [what was verified](reports/verification.md), [acceptance criteria](docs/acceptance.md) |
| Connect to it | [API, FHIR-shaped and MCP interfaces](docs/interfaces.md) |
| Review risk | [Threat model and controls](docs/security-and-governance.md), [accessibility](docs/accessibility.md) |
| Present it | [Demo and video scripts](docs/demo-script.md), [case study](docs/case-study.md) |
| Read the story | [My AI agent scored better. The gate said no.](https://j2pro.net/articles/proof-before-autonomy.html) |
| See what is missing | [Backlog](docs/backlog.md), [usability study protocol](docs/usability-study.md) |
| Look up a term or source | [Glossary](docs/glossary.md), [references](docs/references.md) |

## Develop

```console
uv run python scripts/check.py    # format, lint, types, tests, case sets and the gate
```

See [CONTRIBUTING](CONTRIBUTING.md). Report security problems as described in [SECURITY](SECURITY.md).

[MIT license](LICENSE). Third-party code is listed in [THIRD_PARTY_NOTICES](THIRD_PARTY_NOTICES.md).
