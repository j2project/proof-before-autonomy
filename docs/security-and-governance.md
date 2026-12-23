# Threat model and controls

Scope: the demonstration on one computer, with simulated personas. The mappings at the end show which concerns were considered. **They are not a claim of compliance or certification.**

## What needs protecting

1. The outcome: no approval proposal without evidence, and no denial by software
2. The record: who decided what, on which version, and why
3. Privacy: no real personal data, and no document text in traces
4. The controls themselves: policies, thresholds and releases

## Trust boundaries

Submitted documents, FHIR bundles, MCP arguments and model output are all untrusted. Policy, prompt and threshold files are trusted only while their hashes match.

## Threats

| Threat | Control | Where it is tested | What remains |
| --- | --- | --- | --- |
| Planted instruction in a document | Model output is typed facts. Rules route. Suspicious text escalates | `test_domain`, adversarial slice | Detection uses patterns and misses some phrasing. One golden case shows a miss: it was routed safely but not flagged |
| Invented citation or quote | Every quote and clause is checked, including quotes inside the prose and those behind an exemption. A bad draft is discarded | `test_model_failures_abstain_and_hide_the_draft`, `test_draft_prose_is_checked_too`, `test_a_waiver_needs_a_real_quote` | A true quote can be taken out of context, and an unquoted paraphrase is not checked against the document |
| Denied fact read as a confirmed one | False answers stay false on intake, and the mock model checks for negation | `test_a_denied_criterion_is_not_met`, `test_questionnaire_answers_keep_their_meaning` | The guard knows common wording only. A live model would need its own cases |
| Outdated policy | Exact lookup by date. Conflicts escalate. The lookup is repeated when a person decides | Stale-policy slice, `test_publishing_a_policy_reopens_cases_it_affects` | Wrong dates in the source would be trusted |
| Excessive agency through MCP | Write tools are not registered by default. The persona is fixed by the operator | `test_mcp_*` | With writes on, the host must obtain real consent |
| Real data pasted in | Every text field is screened before storage. Findings never repeat the text | `test_identifier_shaped_text_is_rejected_without_repeating_it`, `test_no_field_escapes_the_identifier_screen` | Names and unusual formats pass |
| Text leaking through traces or logs | Attribute allowlist. Errors are logged by type, without their message | `test_traces_hold_no_document_text`, `test_errors_and_spans_hold_no_document_text` | The database itself holds case text, unencrypted |
| Loosened thresholds | Registered hash and decision record | `test_thresholds_cannot_be_edited_in_place` | Someone may change the file and the registry together |
| One person pushing a change through | Two approvals by people who did not propose it, tied to one evaluation run | `test_no_role_can_both_propose_and_approve`, `test_approvals_belong_to_one_run` | Personas are simulated |
| Edited audit log or record | Hash-linked events that carry fingerprints of the records | `test_editing_the_audit_log_is_detected`, `test_editing_a_record_is_detected` | A full rebuild of the chain, or removing the newest events, is not detected. Letters and labels have no fingerprint |
| Cross-site requests, script injection, large bodies | Origin check, strict content security policy, escaping, 256 KB limit | `test_security_headers_and_guards` | No rate limit |
| Compromised dependency | Lock file with hashes, pinned actions, audit and scans in CI | CI | New vulnerabilities appear after release |

There is **no authentication and no encryption at rest**. Keep the application on your own computer.

## Emergency stop

1. An operator or the medical director opens **Governance**, gives a reason and stops assessment.
2. New cases go to people with no recommendation, including one that was being assessed at that moment. Existing cases can still be decided.
3. Review the audit log and the failing cases. Add each one to the golden set.
4. Roll back, or prepare a release that passes the gate.
5. Resume with a reason.

## How this lines up with common frameworks

| Framework | Concern | Here | Not here |
| --- | --- | --- | --- |
| NIST AI RMF | Govern | Roles, two approvals, decision records | An organization to carry them out |
| | Map | Intended use and limits on the first screen | Study of real context and affected people |
| | Measure | Slices, held-out set, intervals, calibration | Real-world measurement |
| | Manage | Gate, stop, rollback | Incident process with real staff |
| NIST AI 600-1 | Confabulation | Citation and quote checks | Tests with a live model |
| | Data privacy | Synthetic data, screening, trace allowlist | Formal privacy review |
| | Information security | Injection handling, limited tools | Independent penetration test |
| OWASP Top 10 for LLM Applications (2025) | Prompt injection, sensitive information disclosure, excessive agency, misinformation | Rows above | Model supply chain, because no live model ships |
| HIPAA Security Rule, technical safeguards | Access, audit and integrity controls | Same shape: permission table, audit log, hashes | Authentication, transmission security, encryption, risk analysis, agreements |

Sources are in [references](references.md).
