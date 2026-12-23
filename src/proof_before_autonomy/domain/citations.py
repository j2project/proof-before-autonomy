"""Citation validation: a draft may only cite what was retrieved and is in force.

A fluent rationale that cites the wrong policy version is a critical failure,
not a partial success. This check runs after drafting and before anyone sees the
draft, and any problem discards the draft and makes the system abstain.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date

from proof_before_autonomy.domain.models import (
    CaseSubmission,
    CriterionAssessment,
    CriterionState,
    EvidencePointer,
    FailureCode,
    PolicyVersion,
    RationaleStatement,
)


@dataclass(frozen=True)
class CitationProblem:
    code: FailureCode
    detail: str


def pointer_is_verbatim(pointer: EvidencePointer, submission: CaseSubmission) -> bool:
    """True when the quote appears exactly where the pointer says it does."""
    source = next((e for e in submission.evidence if e.evidence_id == pointer.evidence_id), None)
    return (
        source is not None
        and bool(pointer.quote)
        and source.text[pointer.start : pointer.end] == pointer.quote
    )


_QUOTED = re.compile(r'"([^"]*)"')
_DOCUMENT = re.compile(r"\(([A-Za-z0-9-]{1,40})\)")
#: A draft explains evidence. Words that announce a decision belong to a person.
_DECISION_WORDS = re.compile(
    r"\b(?:approv|den(?:y|ied|ial)|reject|authori[sz]|must be paid)", re.IGNORECASE
)


def _prose_problems(
    statement: RationaleStatement, assessment: CriterionAssessment
) -> list[CitationProblem]:
    """Check what a statement says, not only which clause number it carries."""
    text, name = statement.text, statement.criterion_id
    unquoted = _QUOTED.sub("", text)
    quotes = {p.quote for p in assessment.pointers}
    documents = {p.evidence_id for p in assessment.pointers}
    problems = []
    if set(_QUOTED.findall(text)) - quotes or set(_DOCUMENT.findall(unquoted)) - documents:
        problems.append((FailureCode.EVIDENCE_MISMATCH, f"{name} text quotes an unchecked source"))
    if (statement.kind == "MISSING") != (assessment.state is CriterionState.MISSING):
        problems.append((FailureCode.EVIDENCE_MISMATCH, f"{name} text contradicts its finding"))
    if _DECISION_WORDS.search(unquoted):
        problems.append((FailureCode.RATIONALE_OVERCLAIM, f"{name} text announces a decision"))
    return [CitationProblem(code, detail) for code, detail in problems]


def validate_citations(
    rationale: Sequence[RationaleStatement],
    assessments: Sequence[CriterionAssessment],
    policy: PolicyVersion,
    service_date: date,
    submission: CaseSubmission,
) -> tuple[CitationProblem, ...]:
    """Return every reason the draft cannot be trusted; empty means it passed."""
    problems: list[CitationProblem] = []
    known_clauses = {clause.clause_id for clause in policy.clauses}

    if not policy.covers(service_date):
        problems.append(
            CitationProblem(
                FailureCode.CITATION_WRONG_VERSION,
                f"{policy.ref} is not in force on {service_date.isoformat()}",
            )
        )

    explained: set[str] = set()
    by_criterion = {a.criterion_id: a for a in assessments}
    for statement in rationale:
        for clause_id in statement.clause_ids:
            if clause_id not in known_clauses:
                problems.append(
                    CitationProblem(
                        FailureCode.CITATION_INVENTED, f"{clause_id} is not in {policy.ref}"
                    )
                )
        assessment = by_criterion.get(statement.criterion_id)
        if assessment is None:
            problems.append(
                CitationProblem(FailureCode.EVIDENCE_MISMATCH, "a statement has no criterion")
            )
            continue
        problems += _prose_problems(statement, assessment)
        # Citing a real clause under the wrong criterion does not explain that criterion.
        if assessment.clause_id in statement.clause_ids:
            explained.add(statement.criterion_id)

    problems += [
        CitationProblem(FailureCode.EVIDENCE_MISMATCH, f"{a.criterion_id} has no cited statement")
        for a in assessments
        if a.criterion_id not in explained
    ]
    # Every finding except "missing" rests on a document, and that includes a waiver.
    for a in assessments:
        if a.state is not CriterionState.MISSING and not (
            a.pointers and all(pointer_is_verbatim(p, submission) for p in a.pointers)
        ):
            problems.append(
                CitationProblem(
                    FailureCode.EVIDENCE_MISMATCH, f"{a.criterion_id} quote is not in the source"
                )
            )
    return tuple(problems)
