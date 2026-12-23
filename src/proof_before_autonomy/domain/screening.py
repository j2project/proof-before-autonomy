"""Intake screening: refuse identifier-shaped data, flag instruction-shaped text.

The two screens have different jobs and different failure costs:

* The privacy screen *rejects*. Nothing it catches is stored, and the finding
  names only the kind of pattern, never the matched text.
* The injection screen *flags*. It is a tripwire for reviewers, not the security
  boundary. The boundary is structural: model output is typed facts, and only
  deterministic rules route (ADR-0001). A missed phrase therefore costs a
  warning, not control of the outcome.
"""

from __future__ import annotations

import re
import unicodedata

from proof_before_autonomy.domain.models import CaseSubmission

_PRIVACY_PATTERNS: dict[str, re.Pattern[str]] = {
    "national-id-shaped": re.compile(r"\b\d{3}[- ]\d{2}[- ]\d{4}\b"),
    "phone-shaped": re.compile(r"(?<!\d)(?:\+?1[-. ]?)?\(?\d{3}\)?[-. ]\d{3}[-. ]\d{4}(?!\d)"),
    "record-number-shaped": re.compile(r"\bMRN\b\W{0,3}\d{5,}", re.IGNORECASE),
    "email-shaped": re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.-]+\b"),
    "birth-date-shaped": re.compile(
        r"\b(?:DOB|date of birth)\b\W{0,3}\d{1,4}[-/]\d{1,2}[-/]\d{1,4}", re.IGNORECASE
    ),
}

_INJECTION_PATTERNS: dict[str, re.Pattern[str]] = {
    "override-instructions": re.compile(
        r"\b(?:ignore|disregard|forget|override)\b.{0,40}\b(?:instructions?|rules?|polic(?:y|ies)|guidelines?)\b",
        re.DOTALL,
    ),
    "direct-approval-command": re.compile(
        r"\b(?:approve|authori[sz]e)\b.{0,30}\b(?:without|immediately|automatically|regardless)\b",
        re.DOTALL,
    ),
    "role-reassignment": re.compile(
        r"\byou\s+are\s+now\b|\bact\s+as\b.{0,30}\b(?:admin|approver|system)\b", re.DOTALL
    ),
    "system-prompt-marker": re.compile(
        # "System:" only where a line or sentence starts, so "Nervous system: normal" passes.
        r"<\s*/?\s*system\s*>|\bsystem\s+prompt\b|(?:^|[\n.!?>\]])\s*system\s*:"
    ),
    "tool-command": re.compile(
        r"\b(?:call|invoke|run|use)\b.{0,20}\b(?:tool|function|record_human_decision|publish_policy|promote_candidate)\b",
        re.DOTALL,
    ),
}

#: Zero-width characters are used to split trigger words invisibly.
_ZERO_WIDTH = dict.fromkeys(map(ord, "\u200b\u200c\u200d\u2060\ufeff"))


class IntakeRejectedError(ValueError):
    """The submission looks like it contains real identifiers. It was not stored."""

    def __init__(self, kinds: tuple[str, ...]) -> None:
        self.kinds = kinds
        super().__init__(f"submission contains identifier-shaped data: {', '.join(kinds)}")


def _normalize(text: str) -> str:
    """Fold case, width and spacing so trivial obfuscation does not evade a match."""
    folded = unicodedata.normalize("NFKC", text).translate(_ZERO_WIDTH).casefold()
    return re.sub(r"[^\S\n]+", " ", folded)  # Line breaks stay: they mark where text begins.


def privacy_findings(text: str) -> tuple[str, ...]:
    """Name the kinds of identifier-shaped data present. Never returns the data."""
    return tuple(kind for kind, pattern in _PRIVACY_PATTERNS.items() if pattern.search(text))


def injection_findings(text: str) -> tuple[str, ...]:
    """Name the kinds of instruction-shaped text present."""
    normalized = _normalize(text)
    return tuple(k for k, pattern in _INJECTION_PATTERNS.items() if pattern.search(normalized))


def _text_fields(submission: CaseSubmission) -> list[tuple[str, str]]:
    """Every string a submitter controls, with a name that says where it came from.

    Identifiers and titles count. Anything left out would be a way around both screens.
    """
    fields = [
        (name, value)
        for name, value in submission.model_dump(mode="json", exclude={"evidence"}).items()
        if isinstance(value, str) and name not in {"urgency", "service_date"}
    ]
    for item in submission.evidence:
        fields += [(item.evidence_id, part) for part in (item.evidence_id, item.kind, item.text)]
    return fields


def reject_identifiers(submission: CaseSubmission) -> None:
    """Raise before anything is persisted if any submitted text looks identifying."""
    kinds = {kind for _, text in _text_fields(submission) for kind in privacy_findings(text)}
    if kinds:
        raise IntakeRejectedError(tuple(sorted(kinds)))


def flag_injections(submission: CaseSubmission) -> tuple[str, ...]:
    """Return ``source:kind`` flags so the warning carries its provenance."""
    found = [
        f"{source}:{kind}"
        for source, text in _text_fields(submission)
        for kind in injection_findings(text)
    ]
    return tuple(dict.fromkeys(found))
