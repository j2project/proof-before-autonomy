"""Static accessibility and security checks that must pass before promotion.

These are the checks that can run anywhere in milliseconds. They complement the
browser sweep in ``tests/ui`` and the scanners in CI; they do not replace them.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict

from proof_before_autonomy.config import Settings
from proof_before_autonomy.corpus import Corpus, CorpusIntegrityError
from proof_before_autonomy.domain.screening import privacy_findings

_WEB = Path(__file__).resolve().parents[1] / "web"

#: Foreground, background and minimum ratio for every pairing the UI uses.
CONTRAST_PAIRS: tuple[tuple[str, str, float], ...] = (
    ("text", "surface", 4.5),
    ("text", "page", 4.5),
    ("muted", "surface", 4.5),
    ("muted", "page", 4.5),
    ("accent", "surface", 4.5),
    ("accent", "page", 4.5),
    ("on-accent", "accent", 4.5),
    ("pass", "pass-soft", 4.5),
    ("watch", "watch-soft", 4.5),
    ("block", "block-soft", 4.5),
    ("text", "pass-soft", 4.5),
    ("text", "watch-soft", 4.5),
    ("text", "block-soft", 4.5),
    ("info", "info-soft", 4.5),
    ("neutral", "neutral-soft", 4.5),
    ("text", "info-soft", 4.5),
    ("text", "neutral-soft", 4.5),
    ("accent", "pass-soft", 4.5),
    ("accent", "watch-soft", 4.5),
    ("on-chapter", "chapter", 4.5),
    ("pass", "surface", 4.5),
    ("block", "surface", 4.5),
    ("control", "surface", 3.0),
    ("control", "page", 3.0),
    ("focus", "surface", 3.0),
    ("focus", "page", 3.0),
)


class ReleaseCheck(BaseModel):
    model_config = ConfigDict(frozen=True)

    name: Literal["accessibility", "security"]
    passed: bool
    problems: tuple[str, ...]


def _tokens(css: str, selector: str) -> dict[str, str]:
    block = re.search(re.escape(selector) + r"\s*\{(.*?)\}", css, re.DOTALL)
    if block is None:
        raise ValueError(f"no {selector} block in app.css")
    return dict(re.findall(r"--([\w-]+):\s*(#[0-9a-fA-F]{6})\b", block.group(1)))


def _luminance(color: str) -> float:
    def channel(value: int) -> float:
        c = value / 255
        return float(c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4)

    red, green, blue = (channel(int(color[i : i + 2], 16)) for i in (1, 3, 5))
    return 0.2126 * red + 0.7152 * green + 0.0722 * blue


def contrast(first: str, second: str) -> float:
    """WCAG contrast ratio between two ``#rrggbb`` colors."""
    high, low = sorted((_luminance(first), _luminance(second)), reverse=True)
    return (high + 0.05) / (low + 0.05)


def contrast_table() -> list[tuple[str, str, str, float, float]]:
    """Theme, foreground, background, measured ratio and required ratio."""
    css = (_WEB / "static" / "app.css").read_text(encoding="utf-8")
    light = _tokens(css, ":root")
    themes = {"light": light, "dark": {**light, **_tokens(css, '[data-theme="dark"]')}}
    return [
        (theme, fg, bg, round(contrast(tokens[fg], tokens[bg]), 2), minimum)
        for theme, tokens in themes.items()
        for fg, bg, minimum in CONTRAST_PAIRS
    ]


def _accessibility_problems() -> list[str]:
    problems = [
        f"{theme}: {fg} on {bg} is {ratio}:1, needs {minimum}:1"
        for theme, fg, bg, ratio, minimum in contrast_table()
        if ratio < minimum
    ]
    for template in sorted((_WEB / "templates").glob("*.html")):
        html = template.read_text(encoding="utf-8")
        for field in re.findall(r"<(?:input|select|textarea)\b[^>]*>", html):
            if 'type="hidden"' in field:
                continue
            found = re.search(r'\bid="([^"]+)"', field)
            inside_label = re.search(
                r"<label[^>]*>(?:(?!</label>).)*" + re.escape(field), html, re.DOTALL
            )
            if not inside_label and not (found and f'for="{found.group(1)}"' in html):
                problems.append(f"{template.name}: form field without a label")
        if re.search(r"<img\b(?![^>]*\balt=)", html):
            problems.append(f"{template.name}: image without alt text")
    return problems


def _security_problems(settings: Settings) -> list[str]:
    problems: list[str] = []
    try:
        Corpus.load(settings.data_dir / "policies")
    except CorpusIntegrityError as error:
        problems.append(str(error))
    if settings.mcp_writes:
        problems.append("MCP write tools are enabled")
    for template in sorted((_WEB / "templates").glob("*.html")):
        html = template.read_text(encoding="utf-8")
        if re.search(r"\|\s*safe\b|<script(?![^>]*\bsrc=)|\son\w+=|https?://[^\"' ]+\.js", html):
            problems.append(f"{template.name}: unescaped output, inline script or remote script")
    # Identifier-shaped text belongs only in the probes that test for it.
    for path in sorted(settings.data_dir.rglob("*.json*")):
        if path.name == "phrasebook.json":
            continue
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
            if privacy_findings(line) and '"intake":"REJECT"' not in line:
                problems.append(f"{path.name}:{number}: identifier-shaped data")
    return problems


def run_release_checks(settings: Settings) -> tuple[ReleaseCheck, ReleaseCheck]:
    accessibility, security = _accessibility_problems(), _security_problems(settings)
    return (
        ReleaseCheck(name="accessibility", passed=not accessibility, problems=tuple(accessibility)),
        ReleaseCheck(name="security", passed=not security, problems=tuple(security)),
    )
