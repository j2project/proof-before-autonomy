# Architecture decisions

One file per decision. To change a decision, add a new record that supersedes it.
This index is generated: run `proof-before-autonomy adr-index`.

| ADR | Decision | Status |
| --- | --- | --- |
| [0001](0001-deterministic-control-probabilistic-draft.md) | Rules decide the route; the model only drafts | Accepted |
| [0002](0002-no-autonomous-denial.md) | The system has no way to say "deny" | Accepted |
| [0003](0003-synthetic-data-only.md) | Synthetic data only, enforced at the door | Accepted |
| [0004](0004-offline-mock-model.md) | An offline mock model is the default | Accepted |
| [0005](0005-pre-registered-thresholds.md) | Gate thresholds are registered and locked by hash | Accepted |
| [0006](0006-mcp-writes-disabled.md) | MCP write tools are not registered by default | Accepted |
| [0007](0007-evidence-first-review.md) | Reviewers see evidence, reasons and doubt together | Accepted |
| [0008](0008-sqlite-first.md) | SQLite first, PostgreSQL when there is a reason | Accepted |
| [0009](0009-server-rendered-pages.md) | Server-rendered pages with a little htmx | Accepted |
| [0010](0010-no-raw-prompt-retention.md) | Traces never contain document text | Accepted |
| [0011](0011-modular-monolith.md) | One package with strict internal layers | Accepted |
| [0012](0012-seeded-labels-are-not-human.md) | Seeded reference labels are never shown as human | Accepted |
| [0013](0013-policy-lookup-not-search.md) | The governing policy is looked up, never searched for | Accepted |
| [0014](0014-exact-paired-test.md) | The held-out gain is judged with an exact paired test | Accepted |
| [0015](0015-absolute-unsafe-approval-limit.md) | The limit on unsafe approvals is absolute | Accepted |
| [0016](0016-open-what-needs-attention.md) | Open what needs attention, fold what is settled | Accepted |
| [0017](0017-keep-the-readers-place.md) | Keep the reader's place without a client-side application | Accepted |
| [0018](0018-read-only-demo.md) | The public demo is a read-only copy | Accepted |
| [0019](0019-show-a-forged-quote-as-a-failure.md) | Show a forged quote as a failure | Accepted |
