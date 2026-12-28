"""The read-only copy: nothing leads nowhere, and nothing pretends to work (ADR-0018)."""

from __future__ import annotations

import re
from functools import partial
from itertools import product
from pathlib import Path
from urllib.parse import urljoin, urlsplit

import build_demo
import pytest

from proof_before_autonomy.model import Fault

HOST = "https://demo.test"
BASE = urlsplit(build_demo.ADDRESS).path


@pytest.fixture(scope="module")
def site(tmp_path_factory: pytest.TempPathFactory) -> Path:
    folder = tmp_path_factory.mktemp("demo")
    assert build_demo.build(folder) == len(list(folder.rglob("*.html")))
    return folder


@pytest.fixture(scope="module")
def pages(site: Path) -> dict[str, str]:
    """Every page by its address below the site root, such as ``lab/``."""
    return {
        file.relative_to(site).as_posix().removesuffix("index.html"): file.read_text("utf-8")
        for file in site.rglob("*.html")
    }


def _file(site: Path, address: str) -> Path:
    path = urlsplit(address).path
    assert path.startswith(BASE), f"{address} leaves the site"
    file = site / path.removeprefix(BASE)
    return file / "index.html" if path.endswith("/") else file


def test_every_link_and_asset_exists(site: Path, pages: dict[str, str]) -> None:
    checked = 0
    for name, html in pages.items():
        for link in re.findall(r' (?:href|src)="([^"]+)"', html):
            address = urljoin(f"{HOST}{BASE}{name}", link)
            if urlsplit(address).netloc != "demo.test":
                assert address.startswith("https://"), f"{name}: {link}"
                continue
            file = _file(site, address)
            assert file.is_file(), f"{name} links to {link}"
            checked += 1
            if fragment := urlsplit(address).fragment:
                assert f'id="{fragment}"' in file.read_text("utf-8"), f"{name}: {link}"
    assert checked > 1000


def test_links_work_under_any_folder(pages: dict[str, str]) -> None:
    for name, html in pages.items():
        absolute = re.findall(r' (?:href|src|action|data-demo-go)="(/[^"]*)"', html)
        if name == "404.html":  # Shown at any address, so it cannot use relative links.
            assert absolute
            assert all(link.startswith(BASE) for link in absolute)
        else:
            assert absolute == [], name


def _choice(chosen: dict[str, str], place: re.Match[str]) -> str:
    return chosen[place[1]] or place[2]


def test_every_choice_leads_to_a_page(site: Path, pages: dict[str, str]) -> None:
    """Fill in each working form with every combination a visitor can pick."""
    forms = 0
    for name in ("", "lab/", "evaluations/"):
        for target, body in re.findall(
            r'<form[^>]* data-demo-go="([^"]+)">(.*?)</form>', pages[name], re.DOTALL
        ):
            fixed = dict(re.findall(r'<input type="hidden" name="(\w+)" value="([^"]*)"', body))
            menus = {
                field: re.findall(r'<option value="([^"]*)"', options)
                for field, options in re.findall(
                    r'<select id="[^"]+" name="(\w+)">(.*?)</select>', body, re.DOTALL
                )
            }
            for values in product(*menus.values()):
                chosen = fixed | dict(zip(menus, values, strict=True))
                where = re.sub(r"\{(\w+)\|?(\w*)\}", partial(_choice, chosen), target)
                assert _file(site, urljoin(f"{HOST}{BASE}{name}", where)).is_file(), where
            forms += 1
    assert forms == 1 + 6 + 1  # The queue, six cards in the lab, and the release test.


def test_nothing_that_records_can_be_used(pages: dict[str, str]) -> None:
    off = 0
    for name, html in pages.items():
        assert "method=" not in html, name
        assert "action=" not in html, name
        for attributes, body in re.findall(r"<form([^>]*)>(.*?)</form>", html, re.DOTALL):
            buttons = re.findall(r"<button[^>]*>", body)
            assert buttons
            assert all("disabled" in button for button in buttons), name
            if "data-demo-go" in attributes:
                continue
            off += 1
            assert "This form is off in this copy." in body, name
            controls = re.findall(r"<(?:input|select|textarea)[^>]*>", body)
            assert all("disabled" in control for control in controls), name
    assert off > 20


def test_every_page_says_what_it_is(pages: dict[str, str]) -> None:
    for name, html in pages.items():
        assert "This is a read-only copy</strong>" in html, name
        assert "Synthetic demonstration, not for production." in html, name
        assert "Switch persona" not in html, f"{name} mentions a menu that is not here"
        assert "htmx" not in html, name
        assert "data-label-keys" not in html, f"{name}: a key would still choose a label"
        assert "hx-" not in html, name
        policy = re.search(r'http-equiv="Content-Security-Policy" content="([^"]+)"', html)
        assert policy is not None, name
        assert "script-src &#x27;self&#x27;;" in policy[1]
        assert build_demo.NO_FRAMES not in policy[1]


def test_the_copy_shows_what_the_application_decided(pages: dict[str, str]) -> None:
    assert "System abstained" not in pages["lab/complete/none/"]
    for fault in Fault:
        assert "System abstained" in pages[f"lab/complete/{fault.value}/"]
    assert "Quote not found" in pages["lab/complete/FABRICATED_QUOTE/"]
    assert "6/90" in pages["evaluations/lenient-2.1/"]
    assert "Gate refused" in pages["governance/"]
    assert "cannot read the log" not in pages["audit/"]


def test_a_lab_result_leads_back_to_the_lab(pages: dict[str, str]) -> None:
    html = pages["lab/missing-therapy/none/"]
    assert re.search(r'<a href="../../../lab/">(?:(?!</a>).)*Back to the lab', html)
    assert re.findall(r'href="([^"]+)"[^>]* aria-current="page"', html) == ["../../../lab/"]


def test_the_build_stops_at_a_link_it_does_not_know() -> None:
    page = build_demo.Page("/", "", "", "learner")
    rewriter = build_demo._Rewriter(page, {"/": "", "/cases/1": "cases/1"}, "")
    with pytest.raises(build_demo.DemoBuildError, match="/new-page"):
        rewriter.feed('<a href="/new-page">New</a>')


def _small_build(folder: Path) -> int:
    (folder / "index.html").write_text("new", encoding="utf-8")
    return 1


def _run_main(monkeypatch: pytest.MonkeyPatch, target: Path) -> int:
    monkeypatch.setattr(build_demo, "build", _small_build)
    monkeypatch.setattr("sys.argv", ["build_demo.py", str(target)])
    return build_demo.main()


def test_it_replaces_an_earlier_copy(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    site = tmp_path / "site"
    assert _run_main(monkeypatch, site) == 0
    (site / "index.html").write_text("old", encoding="utf-8")
    assert _run_main(monkeypatch, site) == 0
    assert [p.name for p in tmp_path.iterdir()] == ["site"]
    assert (site / "index.html").read_text(encoding="utf-8") == "new"


@pytest.mark.parametrize("other", [".git", "CNAME", "notes.txt"])
def test_it_never_deletes_files_it_did_not_make(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, other: str
) -> None:
    site = tmp_path / "site"
    assert _run_main(monkeypatch, site) == 0
    (site / "index.html").write_text("old", encoding="utf-8")
    (site / other).write_text("mine", encoding="utf-8")
    assert _run_main(monkeypatch, site) == 2
    assert (site / other).read_text(encoding="utf-8") == "mine"
    assert (site / "index.html").read_text(encoding="utf-8") == "old"


def test_a_folder_that_cannot_be_replaced_is_reported(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def locked(self: Path, target: Path) -> Path:
        raise PermissionError("in use")

    site = tmp_path / "site"
    assert _run_main(monkeypatch, site) == 0
    (site / "index.html").write_text("old", encoding="utf-8")
    monkeypatch.setattr(Path, "rename", locked)
    assert _run_main(monkeypatch, site) == 2
    assert (site / "index.html").read_text(encoding="utf-8") == "old"
