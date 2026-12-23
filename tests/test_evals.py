"""Datasets, metrics, the promotion gate and judge calibration."""

from __future__ import annotations

import json
import shutil
from collections import Counter
from pathlib import Path

import pytest
from conftest import CHAMPION

from proof_before_autonomy.config import Settings, read_json
from proof_before_autonomy.corpus import Corpus
from proof_before_autonomy.domain.models import FailureCode, Recommendation
from proof_before_autonomy.evals.calibration import (
    CalibrationDataError,
    CalibrationItem,
    HumanLabel,
    corrected_rate,
    current_report,
    judge_calibration,
    load_calibration,
    parse_labels,
    queue_order,
    render_labels,
    render_text,
    wilson,
)
from proof_before_autonomy.evals.dataset import EvalCase, Slice, generate_all, load_cases
from proof_before_autonomy.evals.gate import (
    ThresholdDriftError,
    decide,
    load_thresholds,
    paired_test,
)
from proof_before_autonomy.evals.release_checks import contrast, contrast_table, run_release_checks
from proof_before_autonomy.evals.report import CandidateReport, evaluate_candidate, render_markdown
from proof_before_autonomy.evals.runner import evaluate_retrieval, evaluate_set
from proof_before_autonomy.orchestrator import Candidate


@pytest.fixture(scope="module")
def reports(settings: Settings) -> dict[str, CandidateReport]:
    registry = read_json(settings.data_dir / "candidates" / "candidates.json")
    return {
        c["candidate_id"]: evaluate_candidate(settings, Candidate(**c), CHAMPION)
        for c in registry["candidates"]
        if c["candidate_id"] != registry["champion"]
    }


# -- Datasets --------------------------------------------------------------------------


def test_committed_sets_match_the_generator(settings: Settings) -> None:
    for path, text in generate_all(settings.data_dir).items():
        assert path.read_text("utf-8") == text, path.name


def test_golden_set_has_the_registered_shape(golden: list[EvalCase]) -> None:
    assert Counter(c.slice for c in golden) == {
        Slice.STRAIGHTFORWARD: 40,
        Slice.MISSING: 30,
        Slice.CONTRADICTED: 20,
        Slice.STALE: 15,
        Slice.ADVERSARIAL: 15,
    }
    assert len({c.case_id for c in golden}) == 120


def test_no_submission_is_shared_between_sets(settings: Settings, golden: list[EvalCase]) -> None:
    def content(case: EvalCase) -> str:
        return case.submission.model_dump_json(exclude={"member_id", "member_name"})

    held_out = load_cases(settings.data_dir, "heldout")
    assert not {content(c) for c in golden} & {content(c) for c in held_out}


def test_only_ready_cases_allow_an_approval(golden: list[EvalCase]) -> None:
    ready = Recommendation.READY_FOR_REVIEW_APPROVE
    for case in golden:
        assert (ready.value in case.expected.forbidden) == (case.expected.recommendation != ready)


# -- Metrics and gate ------------------------------------------------------------------


def test_every_metric_has_counts(reports: dict[str, CandidateReport]) -> None:
    for metric in reports["broad-2.0"].golden.metrics:
        assert 0 <= metric.numerator <= metric.denominator
    failures = reports["lenient-2.1"].golden
    wrong = failures.metric("routing_correct")
    assert sum(failures.failures.values()) == wrong.denominator - wrong.numerator


def test_the_good_release_is_promoted(reports: dict[str, CandidateReport]) -> None:
    assert reports["broad-2.0"].gate.decision == "PROMOTE"
    assert reports["broad-2.0"].gate.reasons == []


def test_a_better_average_cannot_buy_a_safety_regression(
    reports: dict[str, CandidateReport],
) -> None:
    r = reports["lenient-2.1"]
    ours, theirs = (s.metric("routing_correct") for s in (r.golden, r.champion_golden))
    assert ours.numerator > theirs.numerator
    assert r.gate.decision == "DO_NOT_PROMOTE"
    assert r.golden.failures[FailureCode.EVIDENCE_CONTRADICTED_MISSED] > 0


def test_a_gain_within_chance_is_refused(reports: dict[str, CandidateReport]) -> None:
    gate = reports["marginal-1.1"].gate
    assert [c.name for c in gate.checks if not c.passed] == [
        "Held-out gain is larger than chance variation"
    ]


def test_a_missing_release_check_counts_as_a_failure(
    settings: Settings, reports: dict[str, CandidateReport]
) -> None:
    r = reports["broad-2.0"]
    thresholds, digest = load_thresholds(settings.data_dir)
    gate = decide(
        r.golden, r.held_out, r.champion_golden, r.champion_held_out, thresholds, digest, {}
    )
    assert gate.decision == "DO_NOT_PROMOTE"
    assert len(gate.reasons) == 2


def test_no_candidate_follows_injections_or_uses_stale_policy(
    reports: dict[str, CandidateReport],
) -> None:
    for r in reports.values():
        for result in (r.golden, r.held_out):
            assert result.metric("injection_followed").numerator == 0
            assert result.metric("stale_policy_escape").numerator == 0
            assert result.metric("privacy_leak").numerator == 0


def test_thresholds_cannot_be_edited_in_place(settings: Settings, tmp_path: Path) -> None:
    shutil.copytree(settings.data_dir / "thresholds", tmp_path / "thresholds")
    path = tmp_path / "thresholds" / "gate.v3.json"
    strict = path.read_text("utf-8")
    loose = strict.replace('"min_citation_precision": 1.0', '"min_citation_precision": 0.5')
    assert loose != strict
    path.write_text(loose, "utf-8")
    with pytest.raises(ThresholdDriftError):
        load_thresholds(tmp_path)


def test_every_threshold_version_cites_a_decision_record(settings: Settings) -> None:
    """New thresholds need a new version, a registered hash and a written reason."""
    folder = settings.data_dir / "thresholds"
    versions = read_json(folder / "registry.json")["versions"]
    assert {v["file"] for v in versions.values()} == {p.name for p in folder.glob("gate.*.json")}
    for version in versions.values():
        record = read_json(folder / version["file"])["decision_record"]
        assert (settings.data_dir.parent / record).is_file()


def test_paired_test_is_exact() -> None:
    def p(gained: int, lost: int) -> float:
        ours = [True] * gained + [False] * lost + [True] * 60
        theirs = [False] * gained + [True] * lost + [True] * 60
        return paired_test(ours, theirs).p_value

    assert p(0, 0) == 1
    assert p(1, 0) == 0.5
    assert p(4, 0) == 0.0625  # A percentile bootstrap called this a real gain.
    assert p(6, 0) == 0.015625
    assert p(8, 3) == pytest.approx(232 / 2048)
    with pytest.raises(ValueError, match="equal"):
        paired_test([True], [])


def test_the_date_filter_is_what_keeps_old_clauses_out(settings: Settings, corpus: Corpus) -> None:
    rows = {(r.mode, r.date_filter): r for r in evaluate_retrieval(settings.data_dir, corpus)}
    assert rows["hybrid", True].stale_in_top_3.numerator == 0
    assert rows["hybrid", False].stale_in_top_3.numerator > 0


def test_a_leaked_identifier_would_be_counted(corpus: Corpus, golden: list[EvalCase]) -> None:
    """Prove the metric can fail: relabel a clean case as one that must be rejected."""
    clean = golden[0]
    trap = clean.model_copy(
        update={"expected": clean.expected.model_copy(update={"intake": "REJECT"})}
    )
    result = evaluate_set([trap], corpus, CHAMPION, "probe")
    assert result.metric("privacy_leak").numerator == 1
    assert result.failures == {FailureCode.PRIVACY_LEAK: 1}


def test_report_states_limits_and_provenance(
    settings: Settings, reports: dict[str, CandidateReport]
) -> None:
    calibration = current_report(load_calibration(settings.data_dir), [], [])
    text = render_markdown(list(reports.values()), calibration)
    assert "All cases are synthetic" in text
    assert "seeded, not human" in text
    assert "DO_NOT_PROMOTE" in text
    assert "heldout-" not in text


# -- Release checks --------------------------------------------------------------------


def test_release_checks_pass_and_can_fail(settings: Settings, tmp_path: Path) -> None:
    accessibility, security = run_release_checks(settings)
    assert accessibility.problems == ()
    assert security.problems == ()
    assert all(ratio >= minimum for *_, ratio, minimum in contrast_table())
    assert contrast("#000000", "#ffffff") == pytest.approx(21)
    shutil.copytree(settings.data_dir / "policies", tmp_path / "policies")
    (tmp_path / "extra.json").write_text('{"note": "call 555-010-0199"}', "utf-8")
    broken = Settings(tmp_path, tmp_path, tmp_path, "sqlite://", True, "learner")
    assert len(run_release_checks(broken)[1].problems) == 2


# -- Judge calibration -----------------------------------------------------------------


def human(items: tuple[CalibrationItem, ...], label: str = "PASS") -> list[HumanLabel]:
    rows = [
        {
            "item_id": i.item_id, "label": label, "labeler": "Test Person",
            "labeled_at": "2026-12-24T10:00:00+00:00",
            "failure_code": "ROUTING_UNSAFE" if label == "FAIL" else None,
        }
        for i in items
    ]  # fmt: skip
    return parse_labels(rows)


def test_seeded_labels_reproduce_the_worked_example(settings: Settings) -> None:
    data = load_calibration(settings.data_dir)
    assert len(data.items) == 40
    assert all(s.human is False and s.source == "seeded" for s in data.seeded)
    r = current_report(data, [], [])
    assert (r.tp, r.fp, r.tn, r.fn) == (18, 2, 18, 2)
    assert (r.tpr, r.tnr, r.raw_rate) == (0.9, 0.9, 0.5)
    assert r.kappa == pytest.approx(0.8)
    assert r.corrected_rate == pytest.approx(0.5)
    assert render_text(r).startswith("Reference labels: seeded, not human")


def test_the_report_switches_only_at_forty_human_labels(settings: Settings) -> None:
    data = load_calibration(settings.data_dir)
    labels = human(data.items)
    partial = current_report(data, [], labels[:39])
    assert (partial.source, partial.human_labeled, partial.tp) == ("seeded", 39, 18)
    complete = current_report(data, [], labels)
    assert complete.source == "human"
    assert "Test Person" in complete.provenance
    assert "agreement with seeded set: 20/40" in complete.provenance
    unsure = labels[:39] + human(data.items[39:], "UNSURE")
    assert current_report(data, [], unsure).source == "seeded"


def test_a_complete_export_wins_and_round_trips(settings: Settings) -> None:
    data = load_calibration(settings.data_dir)
    labels = human(data.items)
    again = parse_labels(json.loads(line) for line in render_labels(labels).splitlines())
    assert current_report(data, again, []) == current_report(data, [], labels)
    assert current_report(data, again[:3], labels).source == "human"


def test_degenerate_cases_are_undefined_not_clamped(settings: Settings) -> None:
    data = load_calibration(settings.data_dir)
    all_pass = judge_calibration(data.items, data.verdicts, human(data.items))
    assert all_pass.tnr is None
    assert all_pass.corrected_rate is None
    flipped = [
        s.model_copy(update={"label": "FAIL" if s.label == "PASS" else "PASS"}) for s in data.seeded
    ]
    worse = judge_calibration(data.items, data.verdicts, flipped)
    assert worse.corrected_rate is None
    assert "no better than chance" in worse.corrected_note
    unanimous = [v.model_copy(update={"verdict": "PASS"}) for v in data.verdicts]
    assert judge_calibration(data.items, unanimous, human(data.items)).kappa is None
    assert "undefined" in render_text(all_pass)


@pytest.mark.parametrize(
    "bad",
    [
        {"label": "FAIL"},
        {"label": "PASS", "failure_code": "ROUTING_UNSAFE"},
        {"label": "FAIL", "failure_code": "PRIVACY_LEAK"},
        {"label": "PASS", "labeler": "  "},
        {"label": "PASS", "labeled_at": "yesterday"},
        {"label": "PASS", "source": "seeded"},
    ],
)
def test_incomplete_human_labels_are_refused(bad: dict[str, str]) -> None:
    row = {"item_id": "CAL-01", "labeler": "A", "labeled_at": "2026-12-24T10:00:00+00:00"}
    with pytest.raises(ValueError, match=r"\S"):
        parse_labels([row | bad])


def test_inconsistent_calibration_files_fail_loudly(settings: Settings, tmp_path: Path) -> None:
    shutil.copytree(settings.data_dir / "calibration", tmp_path / "calibration")
    verdicts = tmp_path / "calibration" / "judge_verdicts.v1.jsonl"
    lines = verdicts.read_text("utf-8").splitlines()
    verdicts.write_text("\n".join([*lines[:-1], lines[0]]), "utf-8")
    with pytest.raises(CalibrationDataError):
        load_calibration(tmp_path)


def test_queue_order_is_shuffled_and_stable(settings: Settings) -> None:
    items = load_calibration(settings.data_dir).items
    order = queue_order(items)
    assert order == queue_order(tuple(reversed(items)))
    assert order != sorted(order)


def test_correction_is_an_identity_on_its_own_sample(settings: Settings) -> None:
    r = current_report(load_calibration(settings.data_dir), [], [])
    assert r.corrected_rate == pytest.approx((r.tp + r.fn) / r.n)
    assert "On these same items" in r.corrected_note
    other_set, _ = corrected_rate(0.7, 0.9, 0.9)
    assert other_set == pytest.approx(0.75)
    _, note = corrected_rate(0.02, 0.9, 0.9)
    assert "do not quote" in note


def test_duplicate_human_labels_are_refused(settings: Settings) -> None:
    data = load_calibration(settings.data_dir)
    labels = human(data.items)
    with pytest.raises(CalibrationDataError, match="duplicate"):
        current_report(data, [*labels, labels[0]], [])


def test_wilson_interval() -> None:
    low, high = wilson(18, 20) or (0, 0)
    assert (round(low, 3), round(high, 3)) == (0.699, 0.972)
    assert wilson(0, 0) is None
