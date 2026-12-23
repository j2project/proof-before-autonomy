"""Promises the pages make to the person reading them."""

from __future__ import annotations

import re
from datetime import date
from typing import Any

import pytest
from conftest import COMPLETE, submission
from fastapi.testclient import TestClient

from proof_before_autonomy.access import ACTORS
from proof_before_autonomy.corpus import Corpus
from proof_before_autonomy.domain.models import Decision
from proof_before_autonomy.domain.routing import RULES
from proof_before_autonomy.service import Service
from proof_before_autonomy.web.icons import ICON_FOR, ICONS, icon
from proof_before_autonomy.web.pages import TERMS, templates

day: Any = templates.env.globals["day"]
when: Any = templates.env.globals["when"]


def test_every_code_has_its_own_drawing(corpus: Corpus) -> None:
    codes = {*TERMS, *(d.value for d in Decision), *(r.reason_code for r in RULES)}
    codes |= set(corpus.policies())
    assert codes <= ICON_FOR.keys()
    assert set(ICON_FOR.values()) <= ICONS.keys()


@pytest.mark.parametrize("name", ICONS)
def test_icons_mark_at_most_one_part_and_stay_silent(name: str) -> None:
    svg = str(icon(name))
    assert svg.count('class="w') <= 1
    assert 'aria-hidden="true"' in svg


def test_dates_are_readable_and_exact() -> None:
    assert day(date(2026, 7, 1)) == '<time datetime="2026-07-01">Jul 1, 2026</time>'
    assert day(None) == when(None) == ""
    noon, midnight = "2026-12-05T12:04:09+00:00", "2026-12-05T00:04:09+00:00"
    assert when(noon) == f'<time datetime="{noon}">Dec 5, 2026, 12:04 PM UTC</time>'
    assert "12:04:09 AM UTC" in when(midnight, seconds=True)


@pytest.mark.parametrize("actor", ACTORS)
def test_a_screen_has_one_main_action(client: TestClient, service: Service, actor: str) -> None:
    client.cookies.set("pba_actor", actor)
    cases = [f"/cases/{c['case_id']}" for c in service.list_cases()]
    pages = ["/", "/lab", "/policies", "/evaluations", "/governance", "/labeling", *cases]
    for path in pages:
        assert client.get(path).text.count('class="primary"') <= 1, path


@pytest.mark.parametrize("actor", ACTORS)
def test_every_button_explains_itself(client: TestClient, service: Service, actor: str) -> None:
    client.cookies.set("pba_actor", actor)
    cases = [f"/cases/{c['case_id']}" for c in service.list_cases()]
    for path in ["/", "/lab", "/policies", "/evaluations", "/governance", "/labeling", *cases]:
        for button in re.findall(r"<button\b[^>]*>", client.get(path).text):
            assert re.search(r'data-tip="[^"]{8,}"', button), (path, button)


def test_the_footer_is_the_same_everywhere(client: TestClient) -> None:
    for path in ("/", "/lab", "/governance", "/report", "/nope"):
        footer = client.get(path).text.split("<footer>")[1]
        assert "&copy; 2026 Proof Before Autonomy &middot; Julian Gutierrez" in footer
        assert "Not certified for HIPAA, FHIR or clinical use." in footer


def test_changing_the_theme_keeps_a_search(client: TestClient) -> None:
    def back(address: str) -> str:
        referer = {"referer": f"http://testserver{address}"}
        response = client.post("/preferences", data={"theme": "dark"}, headers=referer)
        return str(response.headers["location"])

    assert back("/policies?q=therapy&on=2026-09-10") == "/policies?q=therapy&on=2026-09-10"
    assert back("/governance?notice=approved") == "/governance"
    assert back("/lab/run?q=1") == "/lab"
    assert "\n" not in back("/policies?q=a%0d%0aSet-Cookie:x")


def test_fonts_are_kept_and_styles_are_checked(client: TestClient) -> None:
    font = client.get("/static/fonts/inter-latin.woff2").headers["cache-control"]
    assert "max-age" in font
    assert client.get("/static/app.css").headers["cache-control"] == "no-cache"


def test_folded_detail_keeps_its_evidence_in_view(client: TestClient, service: Service) -> None:
    """A settled criterion folds to one line, and that line still shows the quote."""
    learner = ACTORS["learner"]
    case_id = service.submit(learner, submission())
    service.assess(learner, case_id)
    html = client.get(f"/cases/{case_id}").text
    summaries = " ".join(re.findall(r"<summary>.*?</summary>", html, re.DOTALL))
    quotes = re.findall(r"<blockquote>(.*?)<cite>", html)
    assert len(quotes) == len(COMPLETE)
    for quote in quotes:
        assert quote in summaries
