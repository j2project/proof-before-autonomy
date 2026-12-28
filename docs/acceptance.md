# Acceptance criteria

Each row says what must be true and how it is shown. **Tested** means an automated check runs it. **Partial** and **Open** say what is missing. Test names are in [tests/](../tests).

## Safety

| Criterion | Status | Evidence |
| --- | --- | --- |
| The system cannot express a denial | Tested | `test_a_denial_recommendation_cannot_be_expressed` |
| Every decision passes through human review | Tested | `test_every_path_to_a_decision_passes_human_review` |
| Approval is proposed only when every criterion is met or waived | Tested, exhaustively over 125 combinations | `test_approval_requires_every_criterion_met_or_waived` |
| Missing evidence leads to a specific request | Tested | `test_each_rule_fires_on_real_text`, `test_the_reviewer_flow` |
| Outdated policy and planted instructions escalate | Tested | `test_each_rule_fires_on_real_text`, `test_disguised_instructions_are_flagged` |
| Any model failure sends the case to a person | Tested | `test_model_failures_abstain_and_hide_the_draft`, `test_any_model_failure_reaches_a_person` |
| A denied fact never counts as evidence | Tested for common wording | `test_a_denied_criterion_is_not_met`, `test_a_denied_exemption_waives_nothing` |
| Invented, uncited or out-of-date citations are caught | Tested | `test_citations_must_be_real_and_in_force`, `test_an_uncited_criterion_is_a_problem`, `test_draft_prose_is_checked_too` |
| A quote that is not in the document is never shown as met | Tested on the page. Open for the JSON record and the appeal packet | `test_a_forged_quote_is_never_shown_as_met` |
| Identifier-shaped text is refused and never repeated | Tested | `test_identifier_shaped_text_is_rejected_without_repeating_it`, `test_rejected_data_is_never_stored` |

## Evaluation

| Criterion | Status | Evidence |
| --- | --- | --- |
| 120 golden cases in a 40/30/20/15/15 mix | Tested | `test_golden_set_has_the_registered_shape` |
| Every metric has a numerator and denominator | Tested | `test_every_metric_has_counts` |
| A better average with a safety regression is refused | Tested | `test_a_better_average_cannot_buy_a_safety_regression` |
| An unsafe active release does not excuse an unsafe candidate | Tested | `test_an_unsafe_active_release_excuses_nothing` |
| A gain within chance variation is refused | Tested | `test_a_gain_within_chance_is_refused` |
| A release is compared with the active one, and an old pass expires | Tested | `test_releases_are_compared_with_the_active_one`, `test_a_withdrawn_release_starts_over` |
| Threshold changes need a new version and a decision record | Tested | `test_thresholds_cannot_be_edited_in_place`, `test_every_threshold_version_cites_a_decision_record` |
| Seeded labels are never shown as human, or mixed with human labels | Tested | `test_the_report_switches_only_at_forty_human_labels` |
| Labeling is blind, and edits keep history | Tested | `test_labeling_is_blind_until_a_label_exists`, `test_label_edits_append_and_unsure_returns_last` |
| Values that cannot be calculated read "undefined" | Tested | `test_degenerate_cases_are_undefined_not_clamped` |
| Human reference labels | Open | 0 of 40 |
| Wrong cases link to their traces | Partial | Listed with a failure code, no link |

## People and screens

| Criterion | Status | Evidence |
| --- | --- | --- |
| A decision needs a reason, and an override needs a code | Tested | `test_reasons_must_be_specific_and_free_of_identifiers`, `test_disagreeing_with_the_system_needs_a_code` |
| Only the medical director can deny | Tested | `test_only_the_medical_director_can_deny_and_must_name_a_criterion` |
| An escalated case needs the medical director | Tested | `test_a_nurse_cannot_undo_an_escalation_by_pending` |
| A policy change reopens the cases it affects | Tested | `test_publishing_a_policy_reopens_cases_it_affects` |
| Two people must approve a policy or release | Tested | `test_publishing_policy_needs_two_people_who_did_not_write_it`, `test_promote_then_roll_back` |
| Support is described in words with counts | Tested | `test_confidence_is_words_with_counts` |
| No dead links, and every status explains itself | Tested | `test_internal_links_and_forms_lead_somewhere` |
| Reflow at 320 pixels, 44-pixel targets, contrast, both themes | Tested | [Browser sweep](../tests/ui/sweep.mjs) |
| A review can be completed with only a keyboard, and without JavaScript | Tested | Browser sweep |
| Works with a screen reader | Open | Not tested |
| Reviewers notice wrong proposals | Open | [Study](usability-study.md) not run |

## Interfaces and operations

| Criterion | Status | Evidence |
| --- | --- | --- |
| Structured errors that never repeat document text or reasons | Tested | `test_errors_are_structured_and_do_not_echo_input` |
| FHIR-shaped submit and inquire, with located errors | Tested | `test_fhir_submit_and_inquire`, `test_bad_bundles_name_the_problem`, `test_malformed_bundles_are_located_errors` |
| MCP is read-only by default, and writes need role, confirmation and reason | Tested | `test_mcp_exposes_only_read_tools_by_default`, `test_mcp_writes_need_role_confirmation_and_reason` |
| Repeating a request changes nothing | Tested | `test_resubmission_and_reassessment_are_idempotent` |
| Edits to the audit log, cases or decisions are detected | Tested | `test_editing_the_audit_log_is_detected`, `test_editing_a_record_is_detected` |
| Two processes can write to one database | Tested | `test_writes_survive_concurrent_use` |
| The online copy leads nowhere wrong, and nothing in it can record a decision | Tested | [test_demo_site.py](../tests/test_demo_site.py), [browser check](../tests/ui/demo.mjs) |
| Works from a clean copy with no key or network | See the [verification record](../reports/verification.md) | |
| Container, code scanning, dependency and secret scans | Configured in [workflows](../.github/workflows) | See the verification record |
