"""Command line: ``proof-before-autonomy <command>``."""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

from proof_before_autonomy import __version__
from proof_before_autonomy.access import ACTORS, DEFAULT_ACTOR
from proof_before_autonomy.config import Settings, read_json, write_text
from proof_before_autonomy.domain.models import CaseSubmission, Outcome, PolicyVersion
from proof_before_autonomy.evals.calibration import render_labels, render_text
from proof_before_autonomy.evals.dataset import EvalCase, generate_all
from proof_before_autonomy.evals.release_checks import contrast_table, run_release_checks
from proof_before_autonomy.evals.report import evaluate_candidate, render_markdown
from proof_before_autonomy.orchestrator import Candidate
from proof_before_autonomy.service import Service
from proof_before_autonomy.store import Store

BOUNDARY = "Synthetic data only. Not for production. Not certified. A person makes every decision."


def _memory_service(settings: Settings) -> Service:
    """A throwaway service, so demo and reports never touch the working database."""
    return Service(settings, Store("sqlite://"))


def _candidates(settings: Settings) -> tuple[Candidate, dict[str, Candidate]]:
    registry = read_json(settings.data_dir / "candidates" / "candidates.json")
    known = {c["candidate_id"]: Candidate(**c) for c in registry["candidates"]}
    return known[registry["champion"]], known


def demo(settings: Settings, _: argparse.Namespace) -> int:
    """Walk through five guided cases and one gate refusal."""
    service = _memory_service(settings)
    print(BOUNDARY)
    for number, scenario in enumerate(service.scenarios, start=1):
        case_id = service.run_scenario(DEFAULT_ACTOR, scenario["scenario_id"])
        outcome = Outcome.model_validate(service.get_case(case_id)["outcome"])
        cited = sorted({c for s in outcome.rationale for c in s.clause_ids})
        print(f"\n{number}. {scenario['title']}")
        print(f"   {outcome.recommendation.value} (rule {outcome.rule_id})")
        print(f"   {outcome.reason}")
        print(f"   {outcome.confidence}. Cites: {', '.join(cited) or 'nothing'}")
    champion, known = _candidates(settings)
    report = evaluate_candidate(settings, known["lenient-2.1"], champion)
    print(f"\n{len(service.scenarios) + 1}. A better average that is less safe")
    print(f"   {report.gate.decision}: {report.candidate.candidate_id}")
    print(f"   Correct: {report.golden.metric('routing_correct')}, "
          f"current release {report.champion_golden.metric('routing_correct')}")  # fmt: skip
    for reason in report.gate.reasons:
        print(f"   - {reason}")
    return 0


def evaluate(settings: Settings, args: argparse.Namespace) -> int:
    """Run the gate. Exits 1 when a candidate is refused, so CI can rely on it."""
    champion, known = _candidates(settings)
    if args.candidate not in known:
        print(f"Unknown candidate. Choose from: {', '.join(known)}", file=sys.stderr)
        return 2
    report = evaluate_candidate(settings, known[args.candidate], champion)
    if args.json:
        print(report.gate.model_dump_json(indent=2))
    else:
        print(f"{report.gate.decision}: {args.candidate}")
        for check in report.gate.checks:
            print(f"  [{'pass' if check.passed else 'FAIL'}] {check.name}: {check.observed}")
    return 0 if report.gate.decision == "PROMOTE" else 1


def write_reports(settings: Settings, _: argparse.Namespace) -> int:
    """Regenerate reports/evaluation.md and .json from a fresh run."""
    champion, known = _candidates(settings)
    reports = [evaluate_candidate(settings, c, champion) for c in known.values() if c != champion]
    calibration = _memory_service(settings).calibration_report()
    write_text(settings.reports_dir / "evaluation.md", render_markdown(reports, calibration))
    # Case-level rows are left out: they can be regenerated and would bury the totals.
    sets = ("golden", "held_out", "champion_golden", "champion_held_out")
    without_cases = {name: {"cases"} for name in sets}
    machine = {
        "candidates": [r.model_dump(mode="json", exclude=without_cases) for r in reports],
        "calibration": calibration.model_dump(mode="json"),
    }
    write_text(settings.reports_dir / "evaluation.json", json.dumps(machine, indent=2) + "\n")
    print("Wrote reports/evaluation.md and reports/evaluation.json")
    return 0


def report(settings: Settings, args: argparse.Namespace) -> int:
    """Print judge calibration, provenance first."""
    result = Service(settings).calibration_report()
    print(result.model_dump_json(indent=2) if args.json else render_text(result))
    return 0


def label(settings: Settings, args: argparse.Namespace) -> int:
    """Show labeling progress, or export finished labels to the repository."""
    service = Service(settings)
    final = [x for x in service.labels() if x.label != "UNSURE"]
    total = len(service.calibration.items)
    print(f"Human labels: {len(final)}/{total}")
    if args.export:
        path = settings.data_dir / "calibration" / "human_labels.jsonl"
        write_text(path, render_labels(final))
        print(f"Exported to {path}. Committing it publishes the labels as human.")
    elif (item := service.next_item()) is not None:
        print(f"Next item: {item}. Run 'proof-before-autonomy serve' and open /labeling.")
    return 0


def serve(settings: Settings, args: argparse.Namespace) -> int:
    """Start the web application on this computer."""
    import uvicorn

    from proof_before_autonomy.web.app import create_app

    print(BOUNDARY)
    print(f"Open http://localhost:{args.port}")
    uvicorn.run(create_app(settings), host=args.host, port=args.port, log_level="warning")
    return 0


def mcp(settings: Settings, _: argparse.Namespace) -> int:
    """Serve MCP over stdio. Prints nothing, because stdout carries the protocol."""
    from proof_before_autonomy.mcp_server import create_server

    service = Service(settings)
    service.seed(ACTORS["learner"])
    create_server(service).run()
    return 0


def generate(settings: Settings, args: argparse.Namespace) -> int:
    """Rebuild the case sets, or check that the committed files match the generator."""
    stale = []
    for path, text in generate_all(settings.data_dir).items():
        if args.check:
            current = path.read_text(encoding="utf-8") if path.exists() else ""
            if current != text:
                stale.append(path.name)
        else:
            write_text(path, text)
            print(f"Wrote {path.name}")
    if stale:
        print(f"Out of date: {', '.join(stale)}", file=sys.stderr)
    return 1 if stale else 0


def checks(settings: Settings, args: argparse.Namespace) -> int:
    """Run the static accessibility and security checks."""
    if args.contrast:
        print("| Theme | Text or mark | Background | Ratio | Needed |")
        print("| --- | --- | --- | --- | --- |")
        for theme, fg, bg, ratio, minimum in contrast_table():
            print(f"| {theme} | {fg} | {bg} | {ratio}:1 | {minimum}:1 |")
        return 0
    results = run_release_checks(settings)
    for result in results:
        print(f"{result.name}: {'pass' if result.passed else 'FAIL'}")
        for problem in result.problems:
            print(f"  - {problem}")
    return 0 if all(r.passed for r in results) else 1


def adr_index(settings: Settings, args: argparse.Namespace) -> int:
    """Rebuild the decision index, or check that it matches the decision files."""
    directory = settings.data_dir.parent / "docs" / "adr"
    rows = []
    for path in sorted(directory.glob("[0-9]*.md")):
        text = path.read_text(encoding="utf-8")
        title = re.search(r"^# ADR-(\d{4}): (.+)$", text, re.MULTILINE)
        status = re.search(r"^- Status: (.+)$", text, re.MULTILINE)
        if title is None or status is None or title.group(1) != path.name[:4]:
            print(
                f"{path.name}: needs a matching '# ADR-NNNN: title' and '- Status:'",
                file=sys.stderr,
            )
            return 1
        rows.append(f"| [{title.group(1)}]({path.name}) | {title.group(2)} | {status.group(1)} |")
    text = (
        "# Architecture decisions\n\n"
        "One file per decision. To change a decision, add a new record that supersedes it.\n"
        "This index is generated: run `proof-before-autonomy adr-index`.\n\n"
        "| ADR | Decision | Status |\n| --- | --- | --- |\n" + "\n".join(rows) + "\n"
    )
    index: Path = directory / "README.md"
    if args.check:
        matches = index.exists() and index.read_text(encoding="utf-8") == text
        if not matches:
            print("docs/adr/README.md is out of date", file=sys.stderr)
        return 0 if matches else 1
    write_text(index, text)
    return 0


def schema(_: Settings, args: argparse.Namespace) -> int:
    """Print the JSON Schema for one of the project's data formats."""
    models: dict[str, Any] = {
        "case": CaseSubmission, "policy": PolicyVersion, "outcome": Outcome, "eval-case": EvalCase,
    }  # fmt: skip
    print(json.dumps(models[args.name].model_json_schema(), indent=2))
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="proof-before-autonomy", description=BOUNDARY)
    parser.add_argument("--version", action="version", version=__version__)
    commands = parser.add_subparsers(dest="command", required=True)

    def command(
        name: str, run: Callable[[Settings, argparse.Namespace], int]
    ) -> argparse.ArgumentParser:
        added = commands.add_parser(name, help=(run.__doc__ or "").splitlines()[0])
        added.set_defaults(run=run)
        return added

    command("demo", demo)
    run_eval = command("eval", evaluate)
    run_eval.add_argument("--candidate", default="broad-2.0")
    run_eval.add_argument("--json", action="store_true")
    command("write-reports", write_reports)
    command("report", report).add_argument("--json", action="store_true")
    command("label", label).add_argument("--export", action="store_true")
    run_serve = command("serve", serve)
    run_serve.add_argument("--host", default="127.0.0.1")
    run_serve.add_argument("--port", type=int, default=8000)
    command("mcp", mcp)
    command("generate", generate).add_argument("--check", action="store_true")
    command("checks", checks).add_argument("--contrast", action="store_true")
    command("adr-index", adr_index).add_argument("--check", action="store_true")
    command("schema", schema).add_argument(
        "name", choices=["case", "policy", "outcome", "eval-case"]
    )

    # Windows consoles may default to a legacy code page.
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    args = parser.parse_args(argv)
    exit_code: int = args.run(Settings.from_env(), args)
    return exit_code
