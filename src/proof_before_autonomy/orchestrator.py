"""The control plane: one pure pass from submission to recommendation.

``assess_case`` touches no database and no network, so the reviewer UI, the API,
MCP and the evaluation harness all exercise exactly the same code. Failure at any
step narrows what the system will say; no failure path leads to an approval.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from proof_before_autonomy.corpus import Corpus
from proof_before_autonomy.domain.assessment import assess_policy, wanted_facts
from proof_before_autonomy.domain.citations import CitationProblem, validate_citations
from proof_before_autonomy.domain.models import (
    CaseState,
    CaseSubmission,
    CriterionAssessment,
    ExtractedFact,
    Outcome,
    PolicyVersion,
    RationaleStatement,
)
from proof_before_autonomy.domain.routing import RULES_VERSION, RoutingContext, route
from proof_before_autonomy.domain.screening import flag_injections, reject_identifiers
from proof_before_autonomy.domain.workflow import Lifecycle
from proof_before_autonomy.model import DraftModel
from proof_before_autonomy.telemetry import TraceRecorder

_MODEL_ATTEMPTS = 2


@dataclass(frozen=True)
class Candidate:
    """A releasable configuration. Any change to it must pass the gate."""

    candidate_id: str
    prompt_version: str
    summary: str


def _call_model[T](
    name: str, model: DraftModel, trace: TraceRecorder, call: Callable[[], list[T]]
) -> list[T] | None:
    """Try a bounded number of times; ``None`` tells the caller to degrade.

    Any exception counts. A model can fail in ways nobody listed, and each of them
    must end with a person looking at the case. Only the error's type is recorded,
    because its message may contain document text.
    """
    for attempt in range(1, _MODEL_ATTEMPTS + 1):
        with trace.step(name, attempt=attempt, model_id=model.model_id) as step:
            try:
                results = call()
            except Exception as error:
                step.fail(error=type(error).__name__)
                continue
            step.set(results=len(results))
            return results
    return None


def _extract(
    model: DraftModel, submission: CaseSubmission, policy: PolicyVersion
) -> list[ExtractedFact]:
    facts = model.extract(submission.evidence, wanted_facts(policy))
    return [ExtractedFact.model_validate(fact) for fact in facts]


def _draft(
    model: DraftModel, assessments: tuple[CriterionAssessment, ...]
) -> list[RationaleStatement]:
    return [RationaleStatement.model_validate(s) for s in model.draft_rationale(assessments)]


def assess_case(
    submission: CaseSubmission,
    corpus: Corpus,
    model: DraftModel,
    candidate: Candidate,
    *,
    stopped: bool = False,
) -> Outcome:
    """Screen, match policy, map evidence, validate citations, then route.

    Raises ``IntakeRejectedError`` before doing anything else if the submission
    contains identifier-shaped data.
    """
    trace = TraceRecorder()
    life = Lifecycle()

    with trace.step("intake.screen") as step:
        reject_identifiers(submission)
        flags = flag_injections(submission)
        step.set(documents=len(submission.evidence), injection_flags=len(flags))
        if flags:
            step.flag()
    life.advance(CaseState.VALIDATED)

    with trace.step("policy.match") as step:
        match = corpus.match(
            submission.plan_id,
            submission.service_code,
            submission.service_date,
            submission.cited_policy_version,
        )
        step.set(status=match.status.value, versions_considered=len(match.considered))
        if match.policy is None or match.status.value != "MATCHED":
            step.flag()

    assessments: tuple[CriterionAssessment, ...] = ()
    rationale: tuple[RationaleStatement, ...] = ()
    problems: tuple[CitationProblem, ...] = ()
    tool_failed = False

    # Without one governing version there is nothing to assess against, and an
    # emergency stop means the model must not be called at all.
    if match.policy is not None and not stopped:
        policy = match.policy
        life.advance(CaseState.POLICY_MATCHED)
        facts = _call_model(
            "model.extract", model, trace, lambda: _extract(model, submission, policy)
        )
        drafted: list[RationaleStatement] | None = None
        if facts is not None:
            assessments = assess_policy(policy, facts)
            life.advance(CaseState.EVIDENCE_MAPPED)
            drafted = _call_model(
                "model.draft_rationale", model, trace, lambda: _draft(model, assessments)
            )
        if drafted is None:
            tool_failed = True
        else:
            rationale = tuple(drafted)
            with trace.step("citations.validate") as step:
                problems = validate_citations(
                    rationale, assessments, policy, submission.service_date, submission
                )
                step.set(problems=len(problems))
                if problems:
                    step.fail(codes=",".join(sorted({p.code.value for p in problems})))
                    rationale = ()  # An unverifiable draft is never shown.
            life.advance(CaseState.RECOMMENDATION_DRAFTED)

    with trace.step("rules.route", rules_version=RULES_VERSION) as step:
        result = route(
            RoutingContext(
                policy_status=match.status,
                assessments=assessments,
                urgency=submission.urgency,
                injection_flags=flags,
                citation_problems=tuple(p.detail for p in problems),
                tool_failed=tool_failed,
                stopped=stopped,
            )
        )
        step.set(rule_id=result.rule_id, recommendation=result.recommendation.value)
    life.land(result.recommendation)

    return Outcome(
        recommendation=result.recommendation,
        rule_id=result.rule_id,
        rules_version=RULES_VERSION,
        reason_code=result.reason_code,
        reason=result.reason,
        confidence=result.confidence,
        alternatives=result.alternatives,
        policy_status=match.status,
        policy_ref=match.policy.ref if match.policy else None,
        assessments=assessments,
        rationale=rationale,
        flags=flags + tuple(f"{p.code.value}:{p.detail}" for p in problems),
        states=tuple(life.path),
        candidate_id=candidate.candidate_id,
        model_id=model.model_id,
        prompt_version=candidate.prompt_version,
        trace_id=trace.trace_id,
        trace=trace.steps,
    )
