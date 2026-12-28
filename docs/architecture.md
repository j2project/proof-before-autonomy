# Architecture

One idea shapes everything here: **the part of the system that can be wrong in new ways must not be the part that decides**. The model reads and drafts. Rules route. People decide. The gate controls what may change.

## Context

```mermaid
flowchart TB
  provider([Provider office]) -->|request and documents| app
  reviewer([Nurse reviewer<br>and medical director]) -->|decisions with reasons| app
  gov([Steward, auditor,<br>builder, operator]) -->|approvals, releases, stop| app
  assistant([AI assistant]) -->|read-only MCP tools| app
  app[Proof Before Autonomy] --> db[(SQLite)]
  app --> files[(Versioned files:<br>policies, prompts, cases, thresholds)]
```

Everything runs on one computer, and the server makes no outbound network call. One page does: the interactive API reference loads its viewer from a public CDN in your browser.

## Layers

```mermaid
flowchart TB
  subgraph adapters [Adapters]
    pages[Web pages] ~~~ api[JSON API] ~~~ fhir[FHIR-shaped] ~~~ mcp[MCP server] ~~~ cli[Command line]
  end
  adapters --> service[Service: permissions, transactions, audit]
  service --> orch[Orchestrator: one assessment, step by step]
  service --> evals[Evaluation: runner, gate, calibration]
  evals --> orch
  orch --> model([Draft model])
  orch --> corpus[Policy corpus]
  service --> store[(Store)]
  orch --> domain[Domain: criteria, routing, citations, lifecycle]
```

The domain is pure Python with no database, web or model code, so its rules can be tested exhaustively. Every interface calls the same service, so a permission is checked in one place. The evaluation harness runs the same orchestrator as the live application, which means it measures the system that is actually used.

The [online copy](https://j2project.github.io/proof-before-autonomy/) is not part of the application. A script opens each page once, saves it, and switches off every form that would record something ([ADR-0018](adr/0018-read-only-demo.md)).

## One assessment

```mermaid
sequenceDiagram
  participant S as Service
  participant O as Orchestrator
  participant C as Policy corpus
  participant M as Draft model
  participant D as Domain rules
  S->>S: Reject identifier-shaped text before storing
  S->>O: Assess case version
  O->>D: Flag instruction-shaped text
  O->>C: Which version governs this plan, service and date?
  C-->>O: One version, or a named conflict
  O->>M: Extract facts for these criteria
  M-->>O: Typed facts, each with a quote
  O->>D: Compare facts with criteria
  O->>M: Draft a rationale
  O->>D: Check every citation and quote
  O->>D: Route: first matching rule wins
  O-->>S: Recommendation, evidence, versions, trace
  S->>S: Save the outcome and an audit event together
```

A model call that fails in any way, or returns the wrong shape, is retried once. After that the case is routed to a person with the failure recorded. The draft is discarded if a quote is not in the document it names, a clause is not in the version in force, or the prose quotes something else or uses the words of a decision. An exemption needs a checked quote too.

## Rules, in order

| Rule | Fires when | Route |
| --- | --- | --- |
| R01 | The emergency stop is on | Abstain |
| R02 | A document contains instruction-shaped text | Escalate to a clinician |
| R03 | No approved policy version covers the request | Abstain |
| R04 | The version cited is outdated or a draft, or versions overlap | Escalate as a policy conflict |
| R05 | The model failed | Abstain |
| R06 | A citation could not be verified | Abstain |
| R07 | Records disagree | Escalate to a clinician |
| R08 | A criterion is documented and not satisfied | Escalate to a clinician |
| R09 | Nothing relevant was submitted | Abstain |
| R10 | The request is expedited and evidence is missing | Escalate to a clinician |
| R11 | Evidence is missing | Ask for it |
| R12 | Every applicable criterion has cited evidence | Ready for review |

## Lifecycle

```mermaid
stateDiagram-v2
  [*] --> RECEIVED
  RECEIVED --> VALIDATED
  VALIDATED --> CONTEXTUALIZED
  CONTEXTUALIZED --> EVIDENCE_MAPPED
  EVIDENCE_MAPPED --> DRAFTED
  DRAFTED --> HUMAN_REVIEW
  DRAFTED --> PENDED
  DRAFTED --> ESCALATED
  DRAFTED --> ABSTAINED
  PENDED --> HUMAN_REVIEW
  ESCALATED --> HUMAN_REVIEW
  ABSTAINED --> HUMAN_REVIEW
  HUMAN_REVIEW --> DECIDED
  DECIDED --> APPEAL_PACKET_READY
```

This is the main path. The exact table is in [workflow.py](../src/proof_before_autonomy/domain/workflow.py). A test proves that the only way into `DECIDED` is through `HUMAN_REVIEW`.

New evidence never edits a case. It creates a new version with its own assessment, and a decision must name the version it was made on. A reviewer who has an old page open gets an error, not a silent mistake. The same happens when a new policy version is published while a case waits: the case must be assessed again before anyone can decide, and its due date stays the same.

## What is versioned

| Thing | How | What happens on a silent edit |
| --- | --- | --- |
| Policies | Version, dates and hash in a manifest | The application refuses to start |
| Gate thresholds | Version and registered hash | The gate refuses to run |
| Prompts | A new file per version | Older releases still use the old file |
| Case sets | Generated from code and committed | A check fails |
| Rules | `RULES_VERSION` stored on each outcome | Review, and tests for each rule |
| Audit events | Each holds the hash of the one before, and a fingerprint of the case, outcome or decision it describes | The integrity check fails |

## If it had to grow

| Pressure | First change |
| --- | --- |
| More than one server process | PostgreSQL, with the same SQLAlchemy models |
| Slow model calls | A queue and a worker. Assessments are already safe to repeat |
| A real model | One class that implements `DraftModel`, plus repeated evaluation runs |
| Thousands of clauses | A learned embedding index behind `ClauseIndex`, still filtered by date first |
| Real users | An identity provider in place of personas. The permission table stays |
| Real health data | A different project: legal agreements, encryption, retention, monitoring and clinical validation |
