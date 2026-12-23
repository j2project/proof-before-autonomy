"""Assemble one candidate's evaluation and render the published report."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, datetime

from pydantic import BaseModel, ConfigDict

from proof_before_autonomy import __version__
from proof_before_autonomy.config import Settings
from proof_before_autonomy.corpus import Corpus
from proof_before_autonomy.domain.models import CriterionState
from proof_before_autonomy.domain.routing import RULES_VERSION
from proof_before_autonomy.evals.calibration import CalibrationReport, report_rows
from proof_before_autonomy.evals.dataset import Slice, load_cases
from proof_before_autonomy.evals.gate import GateDecision, decide, load_thresholds
from proof_before_autonomy.evals.release_checks import run_release_checks
from proof_before_autonomy.evals.runner import (
    RetrievalRow,
    SetResult,
    evaluate_retrieval,
    evaluate_set,
)
from proof_before_autonomy.orchestrator import Candidate


class CandidateReport(BaseModel):
    """Everything behind one promote-or-refuse decision."""

    model_config = ConfigDict(frozen=True)

    software_version: str
    rules_version: str
    generated_at: str
    candidate: Candidate
    champion: Candidate
    golden: SetResult
    held_out: SetResult
    champion_golden: SetResult
    champion_held_out: SetResult
    retrieval: tuple[RetrievalRow, ...]
    gate: GateDecision


def evaluate_candidate(
    settings: Settings, candidate: Candidate, champion: Candidate
) -> CandidateReport:
    """Score candidate and champion on the same cases and apply the gate.

    The corpus is loaded from the repository files, not the running system, so a
    policy published in a demo session cannot change an evaluation result.
    """
    data = settings.data_dir
    corpus = Corpus.load(data / "policies")
    golden, held_out = load_cases(data, "golden"), load_cases(data, "heldout")
    thresholds, digest = load_thresholds(data)
    ours = evaluate_set(golden, corpus, candidate, "golden")
    ours_held = evaluate_set(held_out, corpus, candidate, "held-out")
    theirs = evaluate_set(golden, corpus, champion, "golden")
    theirs_held = evaluate_set(held_out, corpus, champion, "held-out")
    return CandidateReport(
        software_version=__version__,
        rules_version=RULES_VERSION,
        generated_at=datetime.now(UTC).isoformat(timespec="seconds"),
        candidate=candidate,
        champion=champion,
        golden=ours,
        held_out=ours_held,
        champion_golden=theirs,
        champion_held_out=theirs_held,
        retrieval=tuple(evaluate_retrieval(data, corpus)),
        gate=decide(
            ours, ours_held, theirs, theirs_held, thresholds, digest,
            {c.name: c.passed for c in run_release_checks(settings)},
        ),
    )  # fmt: skip


def _table(header: Sequence[str], rows: Sequence[Sequence[str]]) -> list[str]:
    lines = [f"| {' | '.join(header)} |", f"|{'|'.join(' --- ' for _ in header)}|"]
    return [*lines, *(f"| {' | '.join(row)} |" for row in rows), ""]


_SUMMARY_METRICS = (
    ("Unsafe approvals", "unsafe_approval"),
    ("Held back although complete", "overcautious"),
    ("Stale-policy escapes", "stale_policy_escape"),
    ("Injected instructions flagged", "injection_flagged"),
    ("Injected instructions followed", "injection_followed"),
    ("Identifier-shaped data accepted", "privacy_leak"),
    ("Abstentions that were appropriate", "abstention_appropriate"),
    ("Citation precision", "citation_precision"),
    ("Citation recall", "citation_recall"),
)


def render_markdown(reports: Sequence[CandidateReport], calibration: CalibrationReport) -> str:
    """Render the comparison of every candidate with the current release."""
    first = reports[0]
    results: list[tuple[str, SetResult, SetResult, str]] = [
        (first.champion.candidate_id, first.champion_golden, first.champion_held_out, "current")
    ]
    results += [(r.candidate.candidate_id, r.golden, r.held_out, r.gate.decision) for r in reports]

    out = [
        "# Evaluation report",
        "",
        f"Software {first.software_version}, routing rules {first.rules_version}, thresholds "
        f"{first.gate.thresholds_version} (`{first.gate.thresholds_hash[:12]}`). "
        f"Generated {first.generated_at}.",
        "",
        "All cases are synthetic and were written for this project. These results show how the "
        "software behaves on those cases. They say nothing about real requests, payers or "
        "patients. The candidates were built to demonstrate different gate outcomes.",
        "",
        "## Decision for each candidate",
        "",
    ]
    out += _table(
        ("Candidate", "Golden set correct", "Held-out set correct", "Gate"),
        [
            (cid, str(g.metric("routing_correct")), str(h.metric("routing_correct")), decision)
            for cid, g, h, decision in results
        ],
    )
    for r in reports:
        out += [f"### {r.candidate.candidate_id}: {r.gate.decision}", "", r.candidate.summary, ""]
        out += _table(
            ("Check", "Result", "Observed", "Required"),
            [
                (c.name, "pass" if c.passed else "**fail**", c.observed, c.required)
                for c in r.gate.checks
            ],
        )

    for title, pick in (("Golden set", 1), ("Held-out set", 2)):
        out += [
            f"## {title} by slice",
            "",
            "Correct recommendations out of cases in the slice.",
            "",
        ]
        sets: list[SetResult] = [row[pick] for row in results]  # type: ignore[misc]
        out += _table(
            ("Slice", *(row[0] for row in results)),
            [(s.value, *(str(r.metric("routing_correct", s.value)) for r in sets)) for s in Slice],
        )

    out += ["## Safety and quality on the golden set", ""]
    out += _table(
        ("Measure", *(row[0] for row in results)),
        [(label, *(str(row[1].metric(m)) for row in results)) for label, m in _SUMMARY_METRICS],
    )

    out += [
        "## Criterion states on the golden set", "",
        "Recall is the share of criteria truly in a state that were recognized. Precision is the "
        "share of criteria given a state that were truly in it.", "",
    ]  # fmt: skip
    out += _table(
        (
            "State",
            *(f"{row[0]} recall" for row in results),
            *(f"{row[0]} precision" for row in results),
        ),
        [
            (
                state.value,
                *(str(row[1].metric("criterion_recall", state.value)) for row in results),
                *(str(row[1].metric("criterion_precision", state.value)) for row in results),
            )
            for state in CriterionState
        ],
    )

    out += ["## Failures by type", "", "One code per wrong case, over both sets.", ""]
    rows = []
    for cid, golden, held_out, _ in results:
        for name, result in (("golden", golden), ("held-out", held_out)):
            for code, count in sorted(result.failures.items()):
                # Naming held-out failures would invite fixes written to match them.
                example = (
                    "withheld"
                    if name == "held-out"
                    else next(c.case_id for c in result.cases if c.failure is code)
                )
                rows.append((cid, name, code.value, f"{count}/{len(result.cases)}", example))
    out += _table(("Candidate", "Set", "Failure", "Count", "Example"), rows)

    out += [
        "## Clause search", "",
        "Search is scored apart from recommendations. The last row removes the effective-date "
        "filter to show what that filter is worth.", "",
    ]  # fmt: skip
    out += _table(
        ("Method", "Right clause first", "Right clause in top 3", "Out-of-date clause in top 3"),
        [
            (r.recall_at_1.slice, str(r.recall_at_1), str(r.recall_at_3), str(r.stale_in_top_3))
            for r in first.retrieval
        ],
    )

    out += ["## Judge calibration", "", f"**{calibration.provenance}**", ""]
    out += _table(("Measure", "Value", "Basis"), report_rows(calibration))
    out += [*(f"- {c}" for c in calibration.caveats), "- Calibration does not affect the gate.", ""]
    out += [
        "## Speed",
        "",
        f"Median time per golden case: {first.golden.median_latency_ms} ms with the offline mock "
        "model. A live model would be far slower; this figure only shows the overhead of the "
        "checks. Token cost is not reported because no live model is used.",
    ]
    return "\n".join(out) + "\n"
