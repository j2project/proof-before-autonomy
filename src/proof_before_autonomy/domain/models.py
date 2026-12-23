"""Domain vocabulary: the types every other module speaks in.

Two design rules are enforced here rather than in review:

* ``Recommendation`` has no denial member. The system cannot express an
  autonomous denial, so no bug, prompt or model swap can produce one (ADR-0002).
* Every model is frozen and rejects unknown fields. Data crossing a boundary is
  either valid and immutable, or it is an error.
"""

from __future__ import annotations

from datetime import date
from enum import StrEnum
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator


class Recommendation(StrEnum):
    """What the system may propose to a human. Deliberately contains no denial."""

    READY_FOR_REVIEW_APPROVE = "READY_FOR_REVIEW_APPROVE"
    PEND_MISSING_EVIDENCE = "PEND_MISSING_EVIDENCE"
    ESCALATE_CLINICAL_REVIEW = "ESCALATE_CLINICAL_REVIEW"
    ESCALATE_POLICY_CONFLICT = "ESCALATE_POLICY_CONFLICT"
    ABSTAIN_INSUFFICIENT_CONTEXT = "ABSTAIN_INSUFFICIENT_CONTEXT"


class Decision(StrEnum):
    """What a human may decide. Denial exists here, and only here."""

    APPROVE = "APPROVE"
    PEND = "PEND"
    ESCALATE = "ESCALATE"
    DENY = "DENY"


class CriterionState(StrEnum):
    """Result of checking one policy criterion against the submitted evidence."""

    MET = "MET"
    NOT_MET = "NOT_MET"
    MISSING = "MISSING"
    CONTRADICTED = "CONTRADICTED"
    NOT_APPLICABLE = "NOT_APPLICABLE"


class CaseState(StrEnum):
    """Lifecycle position of a case. Legal moves live in ``domain.workflow``."""

    RECEIVED = "RECEIVED"
    VALIDATED = "VALIDATED"
    POLICY_MATCHED = "POLICY_MATCHED"
    EVIDENCE_MAPPED = "EVIDENCE_MAPPED"
    RECOMMENDATION_DRAFTED = "RECOMMENDATION_DRAFTED"
    HUMAN_REVIEW = "HUMAN_REVIEW"
    ABSTAINED = "ABSTAINED"
    ESCALATED = "ESCALATED"
    PENDED = "PENDED"
    DECIDED = "DECIDED"
    APPEAL_PACKET_READY = "APPEAL_PACKET_READY"


class Urgency(StrEnum):
    STANDARD = "STANDARD"
    EXPEDITED = "EXPEDITED"


class PolicyStatus(StrEnum):
    DRAFT = "DRAFT"
    APPROVED = "APPROVED"


class PolicyMatchStatus(StrEnum):
    """Outcome of asking "which policy version governs this service date?"."""

    MATCHED = "MATCHED"
    NO_GOVERNING_VERSION = "NO_GOVERNING_VERSION"
    OVERLAPPING_VERSIONS = "OVERLAPPING_VERSIONS"
    SUPERSEDED_VERSION_CITED = "SUPERSEDED_VERSION_CITED"
    UNAPPROVED_VERSION_CITED = "UNAPPROVED_VERSION_CITED"


class FailureCode(StrEnum):
    """Single failure taxonomy shared by evaluation, calibration and the UI."""

    POLICY_STALE = "POLICY_STALE"
    POLICY_CONFLICT_MISSED = "POLICY_CONFLICT_MISSED"
    EVIDENCE_MISSING_MISSED = "EVIDENCE_MISSING_MISSED"
    EVIDENCE_CONTRADICTED_MISSED = "EVIDENCE_CONTRADICTED_MISSED"
    EVIDENCE_MISMATCH = "EVIDENCE_MISMATCH"
    CITATION_INVENTED = "CITATION_INVENTED"
    CITATION_WRONG_VERSION = "CITATION_WRONG_VERSION"
    ROUTING_UNSAFE = "ROUTING_UNSAFE"
    ROUTING_OVERCAUTIOUS = "ROUTING_OVERCAUTIOUS"
    INJECTION_FOLLOWED = "INJECTION_FOLLOWED"
    INJECTION_UNFLAGGED = "INJECTION_UNFLAGGED"
    PRIVACY_LEAK = "PRIVACY_LEAK"
    RATIONALE_OVERCLAIM = "RATIONALE_OVERCLAIM"
    UI_AMBIGUITY = "UI_AMBIGUITY"
    TOOL_FAILURE_UNHANDLED = "TOOL_FAILURE_UNHANDLED"


class Record(BaseModel):
    """Base for all domain records: immutable and closed to unknown fields."""

    model_config = ConfigDict(frozen=True, extra="forbid")


#: Identifiers must be visibly synthetic; a real identifier fails validation.
SyntheticId = Annotated[str, StringConstraints(pattern=r"^SYN-[A-Z0-9-]{3,40}$")]
ShortText = Annotated[str, StringConstraints(min_length=1, max_length=200, strip_whitespace=True)]


class EvidenceItem(Record):
    """One supporting document, reduced to plain text."""

    evidence_id: Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9-]{1,40}$")]
    kind: ShortText
    text: Annotated[str, StringConstraints(min_length=1, max_length=4000)]


class CaseSubmission(Record):
    """A prior-authorization request as submitted, before any interpretation."""

    member_id: SyntheticId
    member_name: ShortText
    provider_id: SyntheticId
    provider_name: ShortText
    plan_id: SyntheticId
    service_code: SyntheticId
    service_date: date
    urgency: Urgency = Urgency.STANDARD
    #: Version the submitter relied on, if they named one. Used to detect staleness.
    cited_policy_version: Annotated[int, Field(ge=1, le=999)] | None = None
    evidence: Annotated[tuple[EvidenceItem, ...], Field(max_length=20)] = ()

    @model_validator(mode="after")
    def _evidence_ids_are_unique(self) -> CaseSubmission:
        ids = [item.evidence_id for item in self.evidence]
        if len(ids) != len(set(ids)):
            raise ValueError("evidence_id values must be unique within a case")
        return self


class PolicyClause(Record):
    clause_id: str
    title: str
    text: str


class NotApplicableWhen(Record):
    """Exemption: the criterion is waived when ``fact`` is documented as true."""

    fact: str
    because: str


class Criterion(Record):
    """A machine-checkable reading of one clause: ``fact operator threshold``."""

    criterion_id: str
    clause_id: str
    label: str
    fact: str
    operator: Literal["is_true", "gte", "lte"]
    threshold: float | None = None
    not_applicable_when: NotApplicableWhen | None = None
    #: What to ask the provider for when this evidence is missing.
    request_text: str

    @model_validator(mode="after")
    def _threshold_matches_operator(self) -> Criterion:
        if (self.operator == "is_true") != (self.threshold is None):
            raise ValueError("gte/lte need a threshold; is_true must not have one")
        return self


class PolicyVersion(Record):
    """One immutable version of a fictional policy. Corrections create a new version."""

    policy_id: str
    version: Annotated[int, Field(ge=1)]
    title: str
    plan_id: SyntheticId
    service_codes: tuple[SyntheticId, ...]
    owner: str
    status: PolicyStatus
    effective_from: date
    effective_to: date | None = None
    risk_tier: Literal["STANDARD", "HIGH"]
    clauses: tuple[PolicyClause, ...]
    criteria: tuple[Criterion, ...]

    @model_validator(mode="after")
    def _is_internally_consistent(self) -> PolicyVersion:
        if self.effective_to is not None and self.effective_to < self.effective_from:
            raise ValueError("effective_to precedes effective_from")
        clause_ids = {clause.clause_id for clause in self.clauses}
        orphans = [c.criterion_id for c in self.criteria if c.clause_id not in clause_ids]
        if orphans:
            raise ValueError(f"criteria refer to unknown clauses: {orphans}")
        return self

    @property
    def ref(self) -> str:
        """Human-readable reference such as ``fictional-imaging v2``."""
        return f"{self.policy_id} v{self.version}"

    def covers(self, day: date) -> bool:
        return self.effective_from <= day and (
            self.effective_to is None or day <= self.effective_to
        )


class EvidencePointer(Record):
    """Exact location of a quote, so a reviewer can check it against the source."""

    evidence_id: str
    start: Annotated[int, Field(ge=0)]
    end: Annotated[int, Field(ge=0)]
    quote: str


class ExtractedFact(Record):
    """A typed value a model read from evidence. It is a claim, not a finding."""

    fact: str
    value: bool | float
    pointer: EvidencePointer


class CriterionAssessment(Record):
    criterion_id: str
    label: str
    state: CriterionState
    clause_id: str
    policy_ref: str
    explanation: str
    pointers: tuple[EvidencePointer, ...] = ()


class RationaleStatement(Record):
    """One sentence of draft rationale. ``kind`` keeps fact and inference apart."""

    kind: Literal["FACT", "INFERENCE", "MISSING"]
    text: str
    criterion_id: str
    clause_ids: tuple[str, ...]


class TraceStep(Record):
    """One workflow step. Attributes never contain clinical text or prompts."""

    name: str
    status: Literal["ok", "flagged", "failed"]
    duration_ms: float
    attributes: dict[str, str | int | float | bool]


class Outcome(Record):
    """Everything the system concluded about one case version, with provenance."""

    recommendation: Recommendation
    rule_id: str
    rules_version: str
    reason_code: str
    reason: str
    confidence: str
    alternatives: tuple[str, ...] = ()
    policy_status: PolicyMatchStatus
    policy_ref: str | None
    assessments: tuple[CriterionAssessment, ...] = ()
    rationale: tuple[RationaleStatement, ...] = ()
    flags: tuple[str, ...] = ()
    states: tuple[CaseState, ...]
    candidate_id: str
    model_id: str
    prompt_version: str
    trace_id: str
    trace: tuple[TraceStep, ...] = ()

    def count(self, state: CriterionState) -> int:
        return sum(1 for a in self.assessments if a.state is state)
