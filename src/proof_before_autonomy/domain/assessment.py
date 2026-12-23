"""Turn extracted facts into criterion states. Pure, deterministic, model-free.

The model reports what a document says. This module decides what that means for
a criterion. Keeping the comparison here means a model cannot declare a
criterion met; it can only point at text, and the text has to pass the test.
"""

from __future__ import annotations

from collections.abc import Sequence

from proof_before_autonomy.domain.models import (
    Criterion,
    CriterionAssessment,
    CriterionState,
    ExtractedFact,
    PolicyVersion,
)


def _satisfies(criterion: Criterion, value: bool | float) -> bool:
    if criterion.operator == "is_true":
        return value is True
    # ``bool`` is a subclass of ``int``; a yes/no answer must never pass a number test.
    if isinstance(value, bool) or criterion.threshold is None:
        return False
    if criterion.operator == "gte":
        return value >= criterion.threshold
    return value <= criterion.threshold


def _requirement(criterion: Criterion) -> str:
    if criterion.operator == "is_true":
        return "The policy requires this to be confirmed."
    bound = "at least" if criterion.operator == "gte" else "at most"
    return f"The policy requires {bound} {criterion.threshold:g}."


def assess_criterion(
    criterion: Criterion, policy: PolicyVersion, facts: Sequence[ExtractedFact]
) -> CriterionAssessment:
    """Assess one criterion.

    Disagreement is judged by outcome, not by raw value: records of 8 and 9 weeks
    both satisfy a 6-week minimum and agree; records of 8 and 2 weeks do not.
    """

    def result(
        state: CriterionState, explanation: str, used: Sequence[ExtractedFact] = ()
    ) -> CriterionAssessment:
        return CriterionAssessment(
            criterion_id=criterion.criterion_id,
            label=criterion.label,
            state=state,
            clause_id=criterion.clause_id,
            policy_ref=policy.ref,
            explanation=explanation,
            pointers=tuple(f.pointer for f in used),
        )

    waiver = criterion.not_applicable_when
    if waiver is not None:
        waiving = [f for f in facts if f.fact == waiver.fact]
        # A disputed exemption is not an exemption: every record must agree.
        if waiving and all(f.value is True for f in waiving):
            return result(CriterionState.NOT_APPLICABLE, waiver.because, waiving)

    relevant = [f for f in facts if f.fact == criterion.fact]
    if not relevant:
        return result(CriterionState.MISSING, "No submitted document addresses this criterion.")

    verdicts = {_satisfies(criterion, f.value) for f in relevant}
    if len(verdicts) > 1:
        return result(
            CriterionState.CONTRADICTED,
            "Submitted documents disagree. A person must resolve which record is right.",
            relevant,
        )
    if verdicts == {True}:
        return result(CriterionState.MET, f"Satisfied. {_requirement(criterion)}", relevant)
    return result(CriterionState.NOT_MET, f"Not satisfied. {_requirement(criterion)}", relevant)


def assess_policy(
    policy: PolicyVersion, facts: Sequence[ExtractedFact]
) -> tuple[CriterionAssessment, ...]:
    """Assess every criterion of ``policy`` in policy order."""
    return tuple(assess_criterion(criterion, policy, facts) for criterion in policy.criteria)


def wanted_facts(policy: PolicyVersion) -> frozenset[str]:
    """Facts the extractor is allowed to look for, including exemption facts."""
    names = {c.fact for c in policy.criteria}
    names |= {c.not_applicable_when.fact for c in policy.criteria if c.not_applicable_when}
    return frozenset(names)
