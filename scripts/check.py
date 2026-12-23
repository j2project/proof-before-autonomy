"""Run every local quality gate. Works the same on Windows, macOS and Linux.

The gates do not depend on each other, so they run at the same time. Output is
printed per gate in a fixed order, and the exit code is non-zero if any failed.
"""

from __future__ import annotations

import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
APP = ("-m", "proof_before_autonomy")

GATES: dict[str, tuple[str, ...]] = {
    "format": ("-m", "ruff", "format", "--check", "."),
    "lint": ("-m", "ruff", "check", "."),
    "types": ("-m", "mypy"),
    "tests": ("-m", "pytest", "--cov", "--cov-report=term", "--cov-fail-under=90"),
    "case sets match generator": (*APP, "generate", "--check"),
    "decision index": (*APP, "adr-index", "--check"),
    "static accessibility and security": (*APP, "checks"),
    "gate promotes the good release": (*APP, "eval", "--candidate", "broad-2.0"),
    "gate refuses the unsafe release": (*APP, "eval", "--candidate", "lenient-2.1"),
    "gate refuses the marginal release": (*APP, "eval", "--candidate", "marginal-1.1"),
}
#: A refusal exits 1. Anything else, including a crash (2 or more), is a failure.
EXPECTED_EXIT = {"gate refuses the unsafe release": 1, "gate refuses the marginal release": 1}


def run(arguments: tuple[str, ...]) -> subprocess.CompletedProcess[str]:
    environment = {**os.environ, "PYTHONPATH": str(ROOT / "src"), "PYTHONIOENCODING": "utf-8"}
    return subprocess.run(  # noqa: S603 - fixed commands defined above
        [sys.executable, *arguments],
        cwd=ROOT,
        env=environment,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )


def main() -> int:
    failed = []
    with ThreadPoolExecutor(max_workers=4) as pool:
        for name, result in zip(GATES, pool.map(run, GATES.values()), strict=True):
            output = result.stdout + result.stderr
            # A Python crash also exits 1, so an expected refusal must also say so.
            expected = EXPECTED_EXIT.get(name, 0)
            passed = result.returncode == expected and (expected == 0 or "DO_NOT_PROMOTE" in output)
            print(f"[{'pass' if passed else 'FAIL'}] {name}")
            if not passed or name == "tests":
                print(output.rstrip())
            if not passed:
                failed.append(name)
    print(f"\n{len(GATES) - len(failed)} of {len(GATES)} gates passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
