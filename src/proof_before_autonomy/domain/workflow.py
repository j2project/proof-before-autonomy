"""Case lifecycle as an explicit transition table.

Any move not listed raises. In particular there is no edge from an automated
state to ``DECIDED``: every path to a determination passes ``HUMAN_REVIEW``.
"""

from __future__ import annotations

from proof_before_autonomy.domain.models import CaseState, Decision, Recommendation

_S = CaseState

TRANSITIONS: dict[CaseState, frozenset[CaseState]] = {
    _S.RECEIVED: frozenset({_S.VALIDATED}),
    _S.VALIDATED: frozenset({_S.POLICY_MATCHED, _S.ABSTAINED, _S.ESCALATED}),
    _S.POLICY_MATCHED: frozenset({_S.EVIDENCE_MAPPED, _S.ABSTAINED, _S.ESCALATED}),
    _S.EVIDENCE_MAPPED: frozenset({_S.RECOMMENDATION_DRAFTED, _S.ABSTAINED, _S.ESCALATED}),
    _S.RECOMMENDATION_DRAFTED: frozenset({_S.HUMAN_REVIEW, _S.ABSTAINED, _S.ESCALATED}),
    _S.ABSTAINED: frozenset({_S.HUMAN_REVIEW}),
    _S.ESCALATED: frozenset({_S.HUMAN_REVIEW}),
    _S.HUMAN_REVIEW: frozenset({_S.DECIDED, _S.PENDED, _S.ESCALATED}),
    # A pended case continues as a new case version, not as an edit to this one.
    _S.PENDED: frozenset(),
    _S.DECIDED: frozenset({_S.APPEAL_PACKET_READY}),
    _S.APPEAL_PACKET_READY: frozenset(),
}

#: States in which a person may record a decision.
AWAITING_HUMAN = frozenset({_S.HUMAN_REVIEW, _S.ESCALATED, _S.ABSTAINED})

_LANDING: dict[Recommendation, CaseState] = {
    Recommendation.READY_FOR_REVIEW_APPROVE: _S.HUMAN_REVIEW,
    Recommendation.PEND_MISSING_EVIDENCE: _S.HUMAN_REVIEW,
    Recommendation.ESCALATE_CLINICAL_REVIEW: _S.ESCALATED,
    Recommendation.ESCALATE_POLICY_CONFLICT: _S.ESCALATED,
    Recommendation.ABSTAIN_INSUFFICIENT_CONTEXT: _S.ABSTAINED,
}

_AFTER_DECISION: dict[Decision, CaseState] = {
    Decision.APPROVE: _S.DECIDED,
    Decision.DENY: _S.DECIDED,
    Decision.PEND: _S.PENDED,
    Decision.ESCALATE: _S.ESCALATED,
}


class IllegalTransitionError(RuntimeError):
    """Raised when code attempts a move the lifecycle does not allow."""


class Lifecycle:
    """Walks one case through the table and remembers the path taken."""

    def __init__(self, start: CaseState = CaseState.RECEIVED) -> None:
        self.path: list[CaseState] = [start]

    @property
    def state(self) -> CaseState:
        return self.path[-1]

    def advance(self, target: CaseState) -> None:
        if target not in TRANSITIONS[self.state]:
            raise IllegalTransitionError(f"{self.state} -> {target} is not allowed")
        self.path.append(target)

    def land(self, recommendation: Recommendation) -> None:
        """Move to the waiting state that matches a recommendation."""
        self.advance(_LANDING[recommendation])

    def decide(self, decision: Decision) -> None:
        """Apply a human decision, passing through ``HUMAN_REVIEW`` if needed."""
        if self.state in {_S.ESCALATED, _S.ABSTAINED}:
            self.advance(_S.HUMAN_REVIEW)
        self.advance(_AFTER_DECISION[decision])
