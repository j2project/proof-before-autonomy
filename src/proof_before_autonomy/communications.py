"""Draft letters and the appeal packet, built from recorded facts only.

Templates, not a model: a letter about someone's care must say exactly what was
decided and why. Every draft waits for a person to approve it, and "sending" is
simulated.
"""

from __future__ import annotations

from typing import Any

from proof_before_autonomy.corpus import Corpus
from proof_before_autonomy.domain.models import (
    CaseSubmission,
    Criterion,
    CriterionState,
    Decision,
    Outcome,
)

_FOOTER = "Synthetic letter from a software demonstration. Not a real coverage decision."


def _criteria(outcome: Outcome, corpus: Corpus) -> dict[str, Criterion]:
    for version in corpus.all_versions():
        if version.ref == outcome.policy_ref:
            return {c.criterion_id: c for c in version.criteria}
    return {}


def missing_items(outcome: Outcome, corpus: Corpus) -> list[str]:
    """What to ask the provider for, in the policy's own words."""
    criteria = _criteria(outcome, corpus)
    return [
        criteria[a.criterion_id].request_text
        for a in outcome.assessments
        if a.state is CriterionState.MISSING and a.criterion_id in criteria
    ]


def draft_letters(
    submission: CaseSubmission,
    outcome: Outcome,
    decision: Decision,
    reason: str,
    criterion_ids: list[str],
    corpus: Corpus,
) -> dict[str, str]:
    """Return ``{audience: text}``. An internal escalation produces no letter."""
    if decision is Decision.ESCALATE:
        return {}
    labels = {a.criterion_id: f"{a.label} ({a.clause_id})" for a in outcome.assessments}
    about = [labels[c] for c in criterion_ids if c in labels]
    service = f"{submission.service_code} on {submission.service_date.isoformat()}"
    policy = outcome.policy_ref or "no governing policy"

    if decision is Decision.APPROVE:
        opening, member = "The request was approved.", "Your request was approved."
    elif decision is Decision.PEND:
        opening = "We need more information before we can decide."
        member = "We asked your provider for more information. No decision has been made yet."
    else:
        opening = "The request was not approved."
        member = "Your request was not approved. You and your provider can appeal."

    provider = [f"Request: {service}", f"Policy: {policy}", "", opening, f"Reason: {reason}"]
    if about:
        provider += ["", "Policy criteria involved:", *(f"- {line}" for line in about)]
    items = missing_items(outcome, corpus)
    if decision is Decision.PEND and items:
        provider += ["", "Please send:", *(f"- {item}" for item in items)]
        provider += ["", "You can add these to the existing request. Do not submit it again."]
    if decision is Decision.DENY:
        provider += ["", "You can ask for the full case packet and appeal this decision."]

    member_lines = [member, "", f"Why: {reason}"]
    if decision is Decision.DENY:
        member_lines += ["", "You can ask for a copy of everything we looked at, at no cost."]
    return {
        "provider": "\n".join([*provider, "", _FOOTER]),
        "member": "\n".join([*member_lines, "", _FOOTER]),
    }


def appeal_packet(case: dict[str, Any], history: list[dict[str, Any]]) -> dict[str, Any]:
    """Everything needed to contest a decision, with versions, in one document."""
    return {
        "notice": _FOOTER,
        "case_id": case["case_id"],
        "decision": case["decisions"][-1] if case["decisions"] else None,
        "policy": (case["outcome"] or {}).get("policy_ref"),
        "rules_version": (case["outcome"] or {}).get("rules_version"),
        "criteria": (case["outcome"] or {}).get("assessments", []),
        "documents": case["submission"]["evidence"],
        "versions": history,
    }
