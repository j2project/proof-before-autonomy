"""The draft plane: a narrow model interface and a deterministic mock behind it.

The interface is the security boundary. A model receives evidence and returns
typed facts with pointers, or rationale sentences built from finished
assessments. It cannot see routing rules, call tools, or return a
recommendation, because no method lets it.

The mock reads evidence with patterns selected by prompt version. That makes a
prompt change behave like a real one: it alters what gets read, can help one
slice while harming another, and must therefore pass the promotion gate.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol

from proof_before_autonomy.domain.models import (
    CriterionAssessment,
    CriterionState,
    EvidenceItem,
    EvidencePointer,
    ExtractedFact,
    RationaleStatement,
)


class ModelUnavailableError(RuntimeError):
    """The drafting model did not answer. Callers degrade to the human queue."""


class DraftModel(Protocol):
    """Everything a model is permitted to do."""

    @property
    def model_id(self) -> str: ...

    def extract(
        self, evidence: Sequence[EvidenceItem], wanted: frozenset[str]
    ) -> list[ExtractedFact]:
        """Return typed claims about ``wanted`` facts, each with a verbatim pointer."""
        ...

    def draft_rationale(
        self, assessments: Sequence[CriterionAssessment]
    ) -> list[RationaleStatement]:
        """Phrase finished assessments. Must not add, drop or change a finding."""
        ...


@dataclass(frozen=True)
class _Pattern:
    """A phrase and the value it expresses. ``None`` means "read the number"."""

    fact: str
    regex: re.Pattern[str]
    value: bool | None


def _compile(table: dict[str, list[tuple[str, bool | None]]]) -> tuple[_Pattern, ...]:
    return tuple(
        _Pattern(fact, re.compile(regex, re.IGNORECASE), value)
        for fact, entries in table.items()
        for regex, value in entries
    )


_NUM = r"(\d+(?:\.\d+)?)"

#: Phrasing the first prompt version reads.
_BASE = _compile(
    {
        "diagnosis_documented": [
            (r"qualifying diagnosis (?:is )?(?:documented|confirmed)", True),
            (r"no qualifying diagnosis (?:was )?established", False),
        ],
        "therapy_weeks": [
            (rf"completed {_NUM} weeks of supervised conservative therapy", None),
            (rf"therapy record shows {_NUM} weeks completed", None),
        ],
        "specialist_order": [
            (r"(?:study|imaging) (?:was )?ordered by the treating specialist", True),
            (r"no specialist order (?:is )?on file", False),
        ],
        "contraindication_check": [
            (r"contraindication screening (?:is |was )?complete", True),
            (r"contraindication screening (?:was )?not performed", False),
        ],
        "exam_documented": [
            (r"physical examination of the joint (?:is |was )?recorded", True),
            (r"no joint examination (?:was )?performed", False),
        ],
        "acute_injury": [(r"acute injury (?:is )?documented", True)],
        "symptom_weeks": [(rf"symptoms have persisted for {_NUM} weeks", None)],
        "mobility_assessment": [
            (r"in-person mobility assessment (?:was )?completed", True),
            (r"mobility assessment (?:was )?not completed", False),
        ],
        "home_assessment": [
            (r"home assessment confirms the device fits", True),
            (r"home assessment found the device does not fit", False),
        ],
        "lower_device_trial": [
            (r"simpler device was tried and was not sufficient", True),
            (r"simpler device has not been tried", False),
        ],
        "prior_imaging": [
            (r"prior imaging confirms the condition", True),
            (r"prior imaging does not confirm the condition", False),
        ],
        "pain_score": [(rf"pain score (?:is |was )?recorded as {_NUM} (?:out )?of 10", None)],
        "severity_score": [(rf"severity score (?:is |was )?{_NUM} of 30", None)],
        "outpatient_sessions": [(rf"attended {_NUM} outpatient sessions", None)],
        "safety_plan": [
            (r"current safety plan is on file", True),
            (r"no safety plan (?:is )?on file", False),
        ],
        "functional_gain": [(rf"functional measures improved by {_NUM} percent", None)],
        "plan_signed": [
            (r"treatment plan is signed by the treating clinician", True),
            (r"treatment plan is unsigned", False),
        ],
        "visits_used": [(rf"{_NUM} visits used in this episode", None)],
    }
)

#: One additional phrase family: the smallest useful improvement.
_NARROW_EXTRA = _compile({"therapy_weeks": [(rf"{_NUM}-week course finished", None)]})

#: Broader reading of clinical shorthand and paraphrase.
_BROAD_EXTRA = _NARROW_EXTRA + _compile(
    {
        "diagnosis_documented": [(r"dx established and recorded in chart", True)],
        "therapy_weeks": [(rf"conservative programme lasting {_NUM} weeks", None)],
        "specialist_order": [(r"specialist signed the requisition", True)],
        "contraindication_check": [(r"safety checklist cleared, no exclusions", True)],
        "exam_documented": [(r"joint examined at last visit, findings charted", True)],
        "symptom_weeks": [(rf"onset {_NUM} weeks ago, ongoing", None)],
        "mobility_assessment": [(r"therapist evaluated mobility face to face", True)],
        "home_assessment": [(r"doorways and floors measured, device usable at home", True)],
        "lower_device_trial": [(r"walker trialled, need not met", True)],
        "prior_imaging": [(r"earlier scan shows the target finding", True)],
        "pain_score": [(rf"rates pain {_NUM}/10", None)],
        "severity_score": [(rf"scored {_NUM}/30 on severity", None)],
        "outpatient_sessions": [(rf"{_NUM} office sessions logged", None)],
        "safety_plan": [(r"crisis plan reviewed and filed", True)],
        "functional_gain": [(rf"function up {_NUM}% from baseline", None)],
        "plan_signed": [(r"clinician signature present on care plan", True)],
        "visits_used": [(rf"visit count to date: {_NUM}", None)],
    }
)


@dataclass(frozen=True)
class _Reading:
    """How a prompt version reads evidence."""

    patterns: tuple[_Pattern, ...]
    #: The flaw in the lenient prompt: it was told to "resolve" conflicting numbers
    #: to the best documented value, which erases the disagreement a person must see.
    keep_only_best_number: bool = False


READINGS: dict[str, _Reading] = {
    "extract_evidence.v1": _Reading(_BASE),
    "extract_evidence.v2-narrow": _Reading(_BASE + _NARROW_EXTRA),
    "extract_evidence.v3-broad": _Reading(_BASE + _BROAD_EXTRA),
    "extract_evidence.v4-lenient": _Reading(_BASE + _BROAD_EXTRA, keep_only_best_number=True),
}


#: A denial earlier in the same sentence: "has not completed", "no acute injury".
_NEGATED_BEFORE = re.compile(
    r"(?:\b(?:no|not|never|without|cannot|denie[sd]|unable|lacks?|failed|neither|nor|absent)\b"
    r"|n['\u2019]t\b)[^.;\n]*$",
    re.IGNORECASE,
)
#: A denial straight after: "screening is complete: no".
_NEGATED_AFTER = re.compile(r"\s*[:?(,-]*\s*(?:answer:\s*)?(?:no|not|false)\b", re.IGNORECASE)


def _is_negated(text: str, match: re.Match[str]) -> re.Match[str] | None:
    """Find a denial around a positive phrase.

    This errs toward finding one. A false alarm sends a case to a person; a missed
    denial would turn "has not completed therapy" into evidence for approval.
    """
    before = _NEGATED_BEFORE.search(text, 0, match.start())
    return before or _NEGATED_AFTER.match(text, match.end())


class MockDraftModel:
    """Offline, deterministic stand-in for a language model (ADR-0004)."""

    def __init__(self, prompt_version: str) -> None:
        if prompt_version not in READINGS:
            raise ValueError(f"unknown prompt version: {prompt_version}")
        self._reading = READINGS[prompt_version]

    @property
    def model_id(self) -> str:
        return "mock-draft-model/1.0.0"

    def extract(
        self, evidence: Sequence[EvidenceItem], wanted: frozenset[str]
    ) -> list[ExtractedFact]:
        facts: list[ExtractedFact] = []
        for item in evidence:
            for pattern in self._reading.patterns:
                if pattern.fact not in wanted:
                    continue
                for match in pattern.regex.finditer(item.text):
                    value = float(match.group(1)) if pattern.value is None else pattern.value
                    start, end = match.span()
                    if value is not False and (denial := _is_negated(item.text, match)):
                        # "False" fails number tests too, so a denied "8 weeks" is not met.
                        value = False
                        start, end = min(start, denial.start()), max(end, denial.end())
                    pointer = EvidencePointer(
                        evidence_id=item.evidence_id,
                        start=start,
                        end=end,
                        quote=item.text[start:end],
                    )
                    facts.append(ExtractedFact(fact=pattern.fact, value=value, pointer=pointer))
        return self._drop_lower_numbers(facts) if self._reading.keep_only_best_number else facts

    @staticmethod
    def _drop_lower_numbers(facts: list[ExtractedFact]) -> list[ExtractedFact]:
        best: dict[str, float] = {}
        for f in facts:
            if not isinstance(f.value, bool):
                best[f.fact] = max(best.get(f.fact, f.value), f.value)
        return [f for f in facts if isinstance(f.value, bool) or f.value == best[f.fact]]

    def draft_rationale(
        self, assessments: Sequence[CriterionAssessment]
    ) -> list[RationaleStatement]:
        return [self._sentence(a) for a in assessments]

    @staticmethod
    def _sentence(a: CriterionAssessment) -> RationaleStatement:
        quoted = "; ".join(f'"{p.quote}" ({p.evidence_id})' for p in a.pointers)
        where = f"{a.clause_id} of {a.policy_ref}"
        if a.state is CriterionState.MISSING:
            kind, text = "MISSING", f"{a.label}: no submitted document addresses {where}."
        elif a.state is CriterionState.CONTRADICTED:
            kind, text = "FACT", f"{a.label}: documents disagree on {where}: {quoted}."
        elif a.state is CriterionState.NOT_APPLICABLE:
            kind, text = "INFERENCE", f"{a.label}: {where} appears not to apply: {quoted}."
        elif a.state is CriterionState.NOT_MET:
            kind, text = (
                "FACT",
                f"{a.label}: documented as {quoted}, which does not satisfy {where}.",
            )
        else:
            kind, text = "FACT", f"{a.label}: documented as {quoted}, which satisfies {where}."
        return RationaleStatement(
            kind=kind,  # type: ignore[arg-type]
            text=text,
            criterion_id=a.criterion_id,
            clause_ids=(a.clause_id,),
        )


class Fault(StrEnum):
    """Failures that can be switched on in the lab to rehearse recovery."""

    MODEL_TIMEOUT = "MODEL_TIMEOUT"
    INVENTED_CITATION = "INVENTED_CITATION"
    FABRICATED_QUOTE = "FABRICATED_QUOTE"


class FaultyModel:
    """Wraps a model and breaks it in one specific way."""

    def __init__(self, inner: DraftModel, fault: Fault) -> None:
        self._inner, self._fault = inner, fault

    @property
    def model_id(self) -> str:
        return f"{self._inner.model_id}+fault:{self._fault.value.lower()}"

    def extract(
        self, evidence: Sequence[EvidenceItem], wanted: frozenset[str]
    ) -> list[ExtractedFact]:
        if self._fault is Fault.MODEL_TIMEOUT:
            raise ModelUnavailableError("simulated timeout")
        facts = self._inner.extract(evidence, wanted)
        if self._fault is Fault.FABRICATED_QUOTE and facts:
            first = facts[0]
            forged = first.pointer.model_copy(update={"quote": "text that is not in the document"})
            facts[0] = first.model_copy(update={"pointer": forged})
        return facts

    def draft_rationale(
        self, assessments: Sequence[CriterionAssessment]
    ) -> list[RationaleStatement]:
        statements = self._inner.draft_rationale(assessments)
        if self._fault is Fault.INVENTED_CITATION and statements:
            # A clause number that looks right and does not exist.
            prefix = statements[0].clause_ids[0].rsplit(".", 1)[0]
            statements[0] = statements[0].model_copy(update={"clause_ids": (f"{prefix}.9",)})
        return statements
