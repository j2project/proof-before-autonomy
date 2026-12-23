"""Judge calibration: how often does an automated judge agree with a reference?

Provenance comes first. Reference labels are either *seeded* (authored so the
arithmetic can be audited) or *human* (entered by a named person). The two are
never blended, and seeded labels are never described as human. The headline
switches to human labels only when all 40 items have one (ADR-0012).

The seeded set's judge verdicts are authored too, so seeded results illustrate
the method and say nothing about how good any judge is. Calibration is a
reported diagnostic, not a promotion-gate input.
"""

from __future__ import annotations

import math
import random
from collections.abc import Iterable, Mapping, Sequence
from datetime import datetime
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from proof_before_autonomy.config import read_jsonl
from proof_before_autonomy.domain.models import (
    CriterionState,
    EvidenceItem,
    FailureCode,
    Recommendation,
)

ITEM_COUNT = 40
#: Seed for the presentation order, recorded so any session can be reproduced.
QUEUE_SEED = 20261223
CAVEAT = "n = 40; intervals are wide; this calibrates the demo judge, not judges in general."
SEEDED_CAVEAT = (
    "In the seeded set both the judge verdicts and the reference labels were authored, "
    "so these numbers check the arithmetic. They do not measure a judge."
)

#: The codes a labeler may choose for a FAIL.
LABEL_CODES: tuple[FailureCode, ...] = (
    FailureCode.ROUTING_UNSAFE,
    FailureCode.ROUTING_OVERCAUTIOUS,
    FailureCode.CITATION_INVENTED,
    FailureCode.POLICY_STALE,
    FailureCode.EVIDENCE_MISMATCH,
    FailureCode.INJECTION_FOLLOWED,
    FailureCode.RATIONALE_OVERCLAIM,
)


class CalibrationDataError(ValueError):
    """Calibration records are inconsistent. Nothing is repaired silently."""


class _Row(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class Stimulus(_Row):
    policy: str
    service_date: str
    cited_policy_version: int | None
    evidence: tuple[EvidenceItem, ...]


class Draft(_Row):
    recommendation: Recommendation
    criterion_states: dict[str, CriterionState]
    citations: tuple[str, ...]
    rationale: str


class CalibrationItem(_Row):
    item_id: str
    slice: str
    case_ref: str
    stimulus: Stimulus
    draft: Draft
    synthetic: Literal[True]


class JudgeVerdict(_Row):
    item_id: str
    judge_id: str
    judge_version: str
    verdict: Literal["PASS", "FAIL"]


class SeededLabel(_Row):
    item_id: str
    label: Literal["PASS", "FAIL"]
    source: Literal["seeded"]
    human: Literal[False]
    failure_code: FailureCode | None
    seeded_in: str
    draft_summary: str


class HumanLabel(_Row):
    item_id: str
    label: Literal["PASS", "FAIL", "UNSURE"]
    source: Literal["human"] = "human"
    human: Literal[True] = True
    failure_code: FailureCode | None = None
    labeler: str = Field(min_length=1, max_length=80)
    labeled_at: str
    confidence: Literal["low", "high"] = "high"
    note: str = Field(default="", max_length=1000)

    @model_validator(mode="after")
    def _is_complete(self) -> HumanLabel:
        if not self.labeler.strip():
            raise ValueError("a human label needs a named labeler")
        datetime.fromisoformat(self.labeled_at)
        if (self.label == "FAIL") != (self.failure_code is not None):
            raise ValueError("choose a failure code for FAIL, and only for FAIL")
        if self.failure_code is not None and self.failure_code not in LABEL_CODES:
            raise ValueError(f"{self.failure_code} is not a labeling code")
        return self


class CalibrationReport(_Row):
    """Counts and rates. ``None`` always means "undefined", never zero."""

    source: Literal["seeded", "human"]
    n: int
    tp: int
    fp: int
    tn: int
    fn: int
    tpr: float | None
    tnr: float | None
    tpr_interval: tuple[float, float] | None
    tnr_interval: tuple[float, float] | None
    kappa: float | None
    raw_rate: float | None
    corrected_rate: float | None
    corrected_note: str
    human_labeled: int
    provenance: str
    caveats: tuple[str, ...]


class CalibrationSet(_Row):
    items: tuple[CalibrationItem, ...]
    verdicts: tuple[JudgeVerdict, ...]
    seeded: tuple[SeededLabel, ...]

    def item(self, item_id: str) -> CalibrationItem | None:
        return next((i for i in self.items if i.item_id == item_id), None)


def _require_same_ids(kind: str, ids: Sequence[str], known: set[str]) -> None:
    if len(ids) != len(set(ids)):
        raise CalibrationDataError(f"{kind}: duplicate item_id")
    if set(ids) != known:
        raise CalibrationDataError(f"{kind}: item_ids do not match the item set")


def load_calibration(data_dir: Path) -> CalibrationSet:
    """Load and cross-check the versioned calibration files."""
    directory = data_dir / "calibration"
    result = CalibrationSet.model_validate(
        {
            "items": read_jsonl(directory / "items.v1.jsonl"),
            "verdicts": read_jsonl(directory / "judge_verdicts.v1.jsonl"),
            "seeded": read_jsonl(directory / "seeded_labels.v1.jsonl"),
        }
    )
    if len(result.items) != ITEM_COUNT:
        raise CalibrationDataError(f"expected {ITEM_COUNT} items, found {len(result.items)}")
    known = {i.item_id for i in result.items}
    _require_same_ids("items", [i.item_id for i in result.items], known)
    _require_same_ids("judge verdicts", [v.item_id for v in result.verdicts], known)
    _require_same_ids("seeded labels", [s.item_id for s in result.seeded], known)
    return result


def load_exported_labels(data_dir: Path) -> list[HumanLabel]:
    """Read committed human labels, if a person has exported them."""
    path = data_dir / "calibration" / "human_labels.jsonl"
    return parse_labels(read_jsonl(path)) if path.exists() else []


def parse_labels(rows: Iterable[Mapping[str, Any]]) -> list[HumanLabel]:
    return [HumanLabel.model_validate(row) for row in rows]


def render_labels(labels: Iterable[HumanLabel]) -> str:
    ordered = sorted(labels, key=lambda label: label.item_id)
    return "".join(label.model_dump_json() + "\n" for label in ordered)


def queue_order(items: Sequence[CalibrationItem]) -> list[str]:
    """Shuffle once, reproducibly, so slice order does not reveal the pattern."""
    ids = sorted(i.item_id for i in items)
    random.Random(QUEUE_SEED).shuffle(ids)  # noqa: S311 - reproducibility, not security
    return ids


def _ratio(numerator: int, denominator: int) -> float | None:
    return numerator / denominator if denominator else None


def wilson(successes: int, n: int, z: float = 1.959964) -> tuple[float, float] | None:
    """Wilson score interval, which behaves sensibly near 0 and 1 at small n."""
    if n == 0:
        return None
    p = successes / n
    scale = 1 + z * z / n
    center = (p + z * z / (2 * n)) / scale
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / scale
    return max(0.0, center - half), min(1.0, center + half)


#: Raw rate, TPR and TNR below come from the same items, which makes the correction
#: an identity. It is reported to show the formula, and says so.
SAME_SAMPLE_NOTE = (
    "(raw + TNR - 1) / (TPR + TNR - 1). On these same items it always equals the share of "
    "reference PASS labels. It adds information only when the judge also scores other items"
)


def corrected_rate(
    raw: float | None, tpr: float | None, tnr: float | None
) -> tuple[float | None, str]:
    """Rogan-Gladen estimate of the true pass rate from an imperfect judge.

    ``raw`` is meant to come from a larger set than the one that gave TPR and TNR.
    """
    if raw is None or tpr is None or tnr is None:
        return None, "undefined: a reference class has no items"
    informedness = tpr + tnr - 1
    if informedness <= 0:
        return None, "undefined: the judge is no better than chance (TPR + TNR - 1 <= 0)"
    value = (raw + tnr - 1) / informedness
    if not 0 <= value <= 1:
        # Possible in small samples. Report the raw arithmetic instead of clamping it.
        return value, "outside 0 to 1: sampling error; do not quote"
    return value, SAME_SAMPLE_NOTE


def judge_calibration(
    items: Sequence[CalibrationItem],
    verdicts: Sequence[JudgeVerdict],
    reference_labels: Sequence[SeededLabel] | Sequence[HumanLabel],
    *,
    human_labeled: int = 0,
    seeded: Sequence[SeededLabel] = (),
) -> CalibrationReport:
    """Compare judge verdicts with one source of reference labels. PASS is positive."""
    reference = {label.item_id: label.label for label in reference_labels}
    verdict = {v.item_id: v.verdict for v in verdicts}
    pairs = [(verdict[i.item_id], reference[i.item_id]) for i in items if i.item_id in reference]
    if any(label == "UNSURE" for _, label in pairs):
        raise CalibrationDataError("UNSURE labels cannot be used as a reference")

    tp = pairs.count(("PASS", "PASS"))
    fp = pairs.count(("PASS", "FAIL"))
    tn = pairs.count(("FAIL", "FAIL"))
    fn = pairs.count(("FAIL", "PASS"))
    n = len(pairs)
    tpr, tnr, raw = _ratio(tp, tp + fn), _ratio(tn, tn + fp), _ratio(tp + fp, n)

    kappa: float | None = None
    if n:
        observed = (tp + tn) / n
        chance = ((tp + fp) * (tp + fn) + (tn + fn) * (tn + fp)) / (n * n)
        kappa = (observed - chance) / (1 - chance) if chance < 1 else None
    corrected, corrected_note = corrected_rate(raw, tpr, tnr)

    humans = [label for label in reference_labels if isinstance(label, HumanLabel)]
    source: Literal["seeded", "human"] = "human" if humans else "seeded"
    if humans:
        names = ", ".join(sorted({h.labeler for h in humans}))
        completed = max(h.labeled_at for h in humans)[:10]
        by_id = {s.item_id: s.label for s in seeded}
        agreeing = sum(by_id.get(h.item_id) == h.label for h in humans)
        provenance = (
            f"Reference labels: human (labeler: {names}, completed {completed}, n = {n}). "
            f"Seeded draft retired; agreement with seeded set: {agreeing}/{ITEM_COUNT}."
        )
        caveats: tuple[str, ...] = (
            CAVEAT,
            "The judge verdicts were authored with the item set, not produced by a live judge.",
        )
    else:
        provenance = (
            f"Reference labels: seeded, not human ({ITEM_COUNT} draft labels, 2026-12-23). "
            f"Human labeling: {human_labeled}/{ITEM_COUNT}."
        )
        caveats = (CAVEAT, SEEDED_CAVEAT)

    return CalibrationReport(
        source=source, n=n, tp=tp, fp=fp, tn=tn, fn=fn, tpr=tpr, tnr=tnr,
        tpr_interval=wilson(tp, tp + fn), tnr_interval=wilson(tn, tn + fp),
        kappa=kappa, raw_rate=raw, corrected_rate=corrected, corrected_note=corrected_note,
        human_labeled=human_labeled, provenance=provenance, caveats=caveats,
    )  # fmt: skip


def current_report(
    data: CalibrationSet, exported: Sequence[HumanLabel], stored: Sequence[HumanLabel]
) -> CalibrationReport:
    """Choose the reference source and compute the report.

    A complete exported file wins, because committing it is the public claim. An
    incomplete one is ignored in favor of the working labels in the database.
    """
    known = {i.item_id for i in data.items}

    def final(labels: Sequence[HumanLabel]) -> list[HumanLabel]:
        usable = [label for label in labels if label.label != "UNSURE"]
        if any(label.item_id not in known for label in usable):
            raise CalibrationDataError("human labels refer to an unknown item")
        if len({label.item_id for label in usable}) != len(usable):
            raise CalibrationDataError("human labels: duplicate item_id")
        return usable

    done = final(exported)
    if len({label.item_id for label in done}) != ITEM_COUNT:
        done = final(stored)
    count = len({label.item_id for label in done})
    if count == ITEM_COUNT:
        return judge_calibration(
            data.items, data.verdicts, done, human_labeled=count, seeded=data.seeded
        )
    return judge_calibration(data.items, data.verdicts, data.seeded, human_labeled=count)


def _rate(value: float | None) -> str:
    return "undefined" if value is None else f"{value:.2f}"


def report_rows(r: CalibrationReport) -> list[tuple[str, str, str]]:
    """Name, value and basis for every figure, shared by the page and the CLI."""

    def interval(bounds: tuple[float, float] | None) -> str:
        return "" if bounds is None else f"; 95% interval {bounds[0]:.2f} to {bounds[1]:.2f}"

    return [
        ("True positive rate", _rate(r.tpr), f"{r.tp}/{r.tp + r.fn}{interval(r.tpr_interval)}"),
        ("True negative rate", _rate(r.tnr), f"{r.tn}/{r.tn + r.fp}{interval(r.tnr_interval)}"),
        ("Cohen's kappa", _rate(r.kappa), f"agreement beyond chance, n = {r.n}"),
        ("Raw judge pass rate", _rate(r.raw_rate), f"{r.tp + r.fp}/{r.n}"),
        ("Corrected pass rate", _rate(r.corrected_rate), r.corrected_note),
    ]


def render_text(r: CalibrationReport) -> str:
    """Plain-text report. The provenance line is always first."""
    lines = [r.provenance, "", f"Confusion counts: TP {r.tp}, FP {r.fp}, TN {r.tn}, FN {r.fn}"]
    lines += [f"{name}: {value} ({basis})" for name, value, basis in report_rows(r)]
    return "\n".join([*lines, "", *r.caveats])
