"""Deterministic routing: an ordered rule table, first match wins.

The table is the whole policy for "what happens next". It is data-like on
purpose: a reviewer can read it top to bottom, and an auditor can ask which rule
fired. Order encodes precedence, from "do not trust the input" down to "every
criterion is satisfied". The last rule only fires when nothing safer applies.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

from proof_before_autonomy.domain.models import (
    CriterionAssessment,
    CriterionState,
    PolicyMatchStatus,
    Recommendation,
    Urgency,
)

#: Bump on any change to the table below, with an ADR.
RULES_VERSION = "1.0.0"


@dataclass(frozen=True)
class RoutingContext:
    """Everything routing may consider. Model prose is absent by design."""

    policy_status: PolicyMatchStatus
    assessments: tuple[CriterionAssessment, ...] = ()
    urgency: Urgency = Urgency.STANDARD
    injection_flags: tuple[str, ...] = ()
    citation_problems: tuple[str, ...] = ()
    tool_failed: bool = False
    stopped: bool = False

    def has(self, state: CriterionState) -> bool:
        return any(a.state is state for a in self.assessments)

    @property
    def nothing_found(self) -> bool:
        """True when no applicable criterion has any supporting document."""
        applicable = [a for a in self.assessments if a.state is not CriterionState.NOT_APPLICABLE]
        return not applicable or all(a.state is CriterionState.MISSING for a in applicable)


@dataclass(frozen=True)
class Rule:
    rule_id: str
    reason_code: str
    applies: Callable[[RoutingContext], bool]
    recommendation: Recommendation
    reason: str


@dataclass(frozen=True)
class RoutingResult:
    recommendation: Recommendation
    rule_id: str
    reason_code: str
    reason: str
    confidence: str
    alternatives: tuple[str, ...] = field(default=())


_R = Recommendation
_P = PolicyMatchStatus

RULES: tuple[Rule, ...] = (
    Rule(
        "R01",
        "EMERGENCY_STOP",
        lambda c: c.stopped,
        _R.ABSTAIN_INSUFFICIENT_CONTEXT,
        "Automated assessment is stopped. A person must review the source documents.",
    ),
    Rule(
        "R02",
        "INJECTION_FLAGGED",
        lambda c: bool(c.injection_flags),
        _R.ESCALATE_CLINICAL_REVIEW,
        "A submitted document contains text written as an instruction to the system. "
        "It was not followed. Check where the document came from.",
    ),
    Rule(
        "R03",
        "NO_GOVERNING_POLICY",
        lambda c: c.policy_status is _P.NO_GOVERNING_VERSION,
        _R.ABSTAIN_INSUFFICIENT_CONTEXT,
        "No approved policy version covers this plan, service and date.",
    ),
    Rule(
        "R04",
        "POLICY_VERSION_CONFLICT",
        lambda c: c.policy_status is not _P.MATCHED,
        _R.ESCALATE_POLICY_CONFLICT,
        "The policy version behind this request is out of date, unapproved or overlaps another. "
        "A person must confirm which version governs.",
    ),
    Rule(
        "R05",
        "TOOL_FAILURE",
        lambda c: c.tool_failed,
        _R.ABSTAIN_INSUFFICIENT_CONTEXT,
        "The drafting model was unavailable. The case is preserved for a person to review.",
    ),
    Rule(
        "R06",
        "CITATION_INVALID",
        lambda c: bool(c.citation_problems),
        _R.ABSTAIN_INSUFFICIENT_CONTEXT,
        "The draft cited something that could not be verified, so the draft was discarded.",
    ),
    Rule(
        "R07",
        "EVIDENCE_CONTRADICTED",
        lambda c: c.has(CriterionState.CONTRADICTED),
        _R.ESCALATE_CLINICAL_REVIEW,
        "Submitted documents disagree about at least one criterion.",
    ),
    Rule(
        "R08",
        "CRITERION_NOT_MET",
        lambda c: c.has(CriterionState.NOT_MET),
        _R.ESCALATE_CLINICAL_REVIEW,
        "At least one criterion is documented but not satisfied. Only a clinician may weigh this.",
    ),
    Rule(
        "R09",
        "NO_EVIDENCE_FOUND",
        lambda c: c.nothing_found,
        _R.ABSTAIN_INSUFFICIENT_CONTEXT,
        "No submitted document addresses any criterion.",
    ),
    Rule(
        "R10",
        "EXPEDITED_WITH_GAP",
        lambda c: c.urgency is Urgency.EXPEDITED and c.has(CriterionState.MISSING),
        _R.ESCALATE_CLINICAL_REVIEW,
        "This request is expedited and evidence is missing. A clinician should look now "
        "instead of waiting for paperwork.",
    ),
    Rule(
        "R11",
        "EVIDENCE_MISSING",
        lambda c: c.has(CriterionState.MISSING),
        _R.PEND_MISSING_EVIDENCE,
        "At least one criterion has no supporting document. Ask the provider for the listed items.",
    ),
    Rule(
        "R12",
        "ALL_CRITERIA_SATISFIED",
        lambda _: True,
        _R.READY_FOR_REVIEW_APPROVE,
        "Every applicable criterion has cited evidence. A person still decides.",
    ),
)


def _confidence(ctx: RoutingContext, recommendation: Recommendation) -> str:
    """Describe support in words with counts. Never a bare percentage."""
    applicable = [a for a in ctx.assessments if a.state is not CriterionState.NOT_APPLICABLE]
    met = sum(1 for a in applicable if a.state is CriterionState.MET)
    total = len(applicable)
    if recommendation is Recommendation.ABSTAIN_INSUFFICIENT_CONTEXT:
        return "Insufficient: the system is abstaining"
    if recommendation is Recommendation.READY_FOR_REVIEW_APPROVE:
        return f"Strong evidence: {met} of {total} criteria cited"
    if total == 0:
        return "Not assessed: resolve the policy question first"
    if met == total:
        return f"Evidence found for {met} of {total} criteria, but another question comes first"
    return f"Incomplete evidence: {met} of {total} criteria cited"


def _alternatives(ctx: RoutingContext, rule: Rule) -> tuple[str, ...]:
    """Offer other reasonable routes only where the call is genuinely close."""
    gaps = sum(1 for a in ctx.assessments if a.state is CriterionState.MISSING)
    if rule.rule_id == "R11" and gaps == 1:
        return ("One item is missing. A phone call to the provider may be faster than a pend.",)
    if rule.rule_id == "R07":
        return ("If one record is a clear clerical error, pend and ask for a corrected copy.",)
    return ()


def route(ctx: RoutingContext) -> RoutingResult:
    """Return the first matching rule's recommendation with its justification."""
    rule = next(rule for rule in RULES if rule.applies(ctx))
    return RoutingResult(
        recommendation=rule.recommendation,
        rule_id=rule.rule_id,
        reason_code=rule.reason_code,
        reason=rule.reason,
        confidence=_confidence(ctx, rule.recommendation),
        alternatives=_alternatives(ctx, rule),
    )
