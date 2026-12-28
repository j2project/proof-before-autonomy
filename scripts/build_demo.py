"""Build a read-only copy of the application that any static web host can serve.

    python scripts/build_demo.py [folder]

The pages come from the application itself, running on an in-memory database, so the
copy cannot show something the application does not do. A static host cannot run
Python, so whatever needs an answer is worked out here: every lab run, every queue
filter and every release test. Forms that would record something are switched off, and
each one says so (ADR-0018).

The build stops if a link has nowhere to go or a form was not dealt with.
"""

from __future__ import annotations

import re
import shutil
import sys
import tempfile
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from html import escape
from html.parser import HTMLParser
from pathlib import Path
from typing import override
from urllib.parse import urlencode, urlsplit

from fastapi.testclient import TestClient

from proof_before_autonomy.access import ACTORS
from proof_before_autonomy.config import Settings
from proof_before_autonomy.domain.models import Decision
from proof_before_autonomy.model import Fault
from proof_before_autonomy.service import Service
from proof_before_autonomy.store import Store
from proof_before_autonomy.web import app as web
from proof_before_autonomy.web.icons import icon

ROOT = Path(__file__).resolve().parents[1]
ASSETS = Path(__file__).with_name("demo")
STATIC = Path(web.__file__).with_name("static")
REPOSITORY = "https://github.com/j2project/proof-before-autonomy"
#: Where the copy is published. Only the "not found" page and link previews need it.
ADDRESS = "https://j2project.github.io/proof-before-autonomy/"
SUMMARY = (
    "A prior-authorization agent on made-up data. It drafts, a person decides, and a gate "
    "can refuse a release that scores better but is less safe."
)

EXAMPLE_SEARCH = "/policies?" + urlencode({"q": "conservative therapy", "on": "2026-09-10"})
EXAMPLE_LABEL = "/labeling/CAL-01"
#: Links to pages that need the running application, and what to open instead.
ELSEWHERE = {"/api/docs": f"{REPOSITORY}/blob/main/docs/interfaces.md"}

#: Forms that still work here. The script fills in the chosen values and opens a page
#: that was built in advance. ``{state|all}`` means "all" when nothing is chosen.
WORKING = {
    "/": "queue/{state|all}/{recommendation|all}",
    "/lab/run": "lab/{scenario_id}/{fault|none}",
    "/evaluations": "evaluations/{candidate_id}",
}
#: Forms that are off here, but have one finished example to look at.
EXAMPLES = {
    "/policies": ("See an example search", EXAMPLE_SEARCH),
    "/labeling": ("See one draft that needs a label", EXAMPLE_LABEL),
}

NO_FRAMES = "frame-ancestors"  # Browsers ignore this rule when a page sets it on itself.
POLICY = "; ".join(
    rule
    for rule in web.SECURITY_HEADERS["Content-Security-Policy"].split("; ")
    if not rule.startswith(NO_FRAMES)
)


@dataclass(frozen=True, slots=True)
class Page:
    """One page of the application, and the folder it is copied to."""

    url: str
    folder: str
    html: str
    actor: str


class DemoBuildError(Exception):
    """The application has something this script does not know how to copy."""


# -- Read the application ----------------------------------------------------------------


def _options(html: str, select_id: str) -> list[str]:
    """Return the values a menu offers, so a new choice is copied without a change here."""
    menu = re.search(rf'<select id="{select_id}".*?</select>', html, re.DOTALL)
    if menu is None:
        raise DemoBuildError(f"There is no menu called {select_id}.")
    return re.findall(r'<option value="([^"]*)"', menu[0])


def collect() -> list[Page]:
    """Use the application the way a visitor would, and keep every page."""
    settings = replace(
        Settings.from_env(), database_url="sqlite://", mcp_writes=False, mcp_actor="learner"
    )
    service = Service(settings, Store("sqlite://"))
    client = TestClient(web.create_app(settings, service), follow_redirects=False)
    pages: list[Page] = []

    def keep(url: str, folder: str, actor: str = "um-reviewer", status: int = 200) -> str:
        client.cookies.clear()  # The queue remembers its filters. A copy should not.
        cookies = f"pba_actor={actor}; pba_labeler={b'Example'.hex()}"
        response = client.get(url, headers={"Cookie": cookies})
        if response.status_code != status:
            raise DemoBuildError(f"{url} answered {response.status_code}, not {status}.")
        pages.append(Page(url, folder, response.text, actor))
        return response.text

    # One case is decided, so the copy can show what a recorded decision looks like.
    guided = {s["title"]: s["scenario_id"] for s in service.scenarios}
    waiting = {guided[c["label"]]: c for c in service.list_cases()}
    done = waiting["complete"]
    service.decide(
        ACTORS["um-reviewer"], done["case_id"], version=done["version"],
        decision=Decision.APPROVE, reason="Every criterion checked against the source documents.",
    )  # fmt: skip

    start = client.get("/evaluations", headers={"Cookie": "pba_actor=learner"}).text
    runs = {
        name: service.run_evaluation(ACTORS["learner"], name)
        for name in _options(start, "candidate")
    }

    queue = keep("/", "")
    for state in _options(queue, "state"):
        for recommendation in _options(queue, "recommendation"):
            chosen = urlencode({"state": state, "recommendation": recommendation})
            keep(f"/?{chosen}", f"queue/{state or 'all'}/{recommendation or 'all'}")
    # The decided case comes first: the switched-off decision form links to it.
    for case in (done, *(c for c in waiting.values() if c is not done)):
        keep(f"/cases/{case['case_id']}", f"cases/{case['case_id']}")
    keep("/lab", "lab", "learner")
    keep("/policies", "policies")
    keep(EXAMPLE_SEARCH, "policies/example-search")
    for policy_id in service.corpus.policies():
        keep(f"/policies/{policy_id}", f"policies/{policy_id}")
    keep("/evaluations", "evaluations", "learner")
    for name, run_id in runs.items():
        keep(f"/evaluations/{run_id}", f"evaluations/{name}", "learner")
    keep("/governance", "governance", "governance-auditor")
    keep("/audit", "audit", "governance-auditor")
    keep("/labeling", "labeling", "learner")
    keep("/labeling/review", "labeling/review", "learner")
    keep(EXAMPLE_LABEL, "labeling/example", "learner")
    keep("/report", "report")
    keep("/this-page-does-not-exist", "404", status=404)

    # Last, so these cases do not appear in the queue or the audit log above.
    for scenario in service.scenarios:
        for fault in (None, *Fault):
            name = scenario["scenario_id"]
            case_id = service.run_scenario(ACTORS["learner"], name, fault)
            keep(f"/cases/{case_id}", f"lab/{name}/{fault.value if fault else 'none'}")
    return pages


# -- Turn an application page into a file --------------------------------------------------


class _Rewriter(HTMLParser):
    """Copy a page tag by tag, changing only links, scripts and forms."""

    def __init__(self, page: Page, folders: dict[str, str], up: str) -> None:
        super().__init__(convert_charrefs=False)
        self.page, self.folders, self.up = page, folders, up
        self.out: list[str] = []
        self.form = ""  # "", "working" or "off"
        self.decided = next(f for f in folders.values() if f.startswith("cases/"))

    # Text, comments and anything unknown pass through exactly as they were.
    def handle_data(self, data: str) -> None:
        self.out.append(data)

    def handle_entityref(self, name: str) -> None:
        self.out.append(f"&{name};")

    def handle_charref(self, name: str) -> None:
        self.out.append(f"&#{name};")

    def handle_comment(self, data: str) -> None:
        self.out.append(f"<!--{data}-->")

    def handle_decl(self, decl: str) -> None:
        self.out.append(f"<!{decl}>")

    @override
    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.out.append(self.get_starttag_text() or "")

    def handle_endtag(self, tag: str) -> None:
        self.out.append(f"</{tag}>")
        if tag == "form":
            self.form = ""

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = {k: v for k, v in attrs if not k.startswith("hx-")}
        original = dict(values)
        after = ""
        if tag == "form":
            values, after = self._form(values)
        for name in ("href", "src"):
            if (link := values.get(name)) and not link.startswith("#"):
                values[name] = self.link(link)
        if (self.form == "off" and tag in {"button", "input", "select", "textarea"}) or (
            self.form == "working" and tag == "button"
        ):
            values["disabled"] = None
        if values == original and len(values) == len(attrs):
            self.out.append((self.get_starttag_text() or "") + after)
            return
        written = "".join(
            f" {k}" if v is None else f' {k}="{escape(v)}"' for k, v in values.items()
        )
        self.out.append(f"<{tag}{written}>{after}")

    def _form(self, values: dict[str, str | None]) -> tuple[dict[str, str | None], str]:
        action = urlsplit(values.pop("action", None) or "").path
        method = values.pop("method", None)
        values.pop("data-busy", None)  # Nothing runs here, so nothing may say it is running.
        if action in WORKING and (action != "/" or method == "get"):
            self.form = "working"
            return values | {"data-demo-go": f"{self.up}{WORKING[action]}/"}, ""
        self.form = "off"
        values.pop("data-label-keys", None)  # P and F would still choose a label.
        example = ""
        if action.endswith("/decision"):
            example = f' <a href="{self.up}{self.decided}/">See a case that was decided</a>.'
        elif action in EXAMPLES:
            words, url = EXAMPLES[action]
            here = self.page.url == url
            example = (
                " This is an example." if here else f' <a href="{self.link(url)}">{words}</a>.'
            )
        return values, f'<p class="demo-off">This form is off in this copy.{example}</p>'

    def link(self, url: str) -> str:
        """Point a link at the copied page, however deep this page is."""
        if url.startswith("https://"):
            return url
        if url in ELSEWHERE:
            return ELSEWHERE[url]
        if url.startswith("/static/"):
            return self.up + url.removeprefix("/")
        address, _, fragment = url.partition("#")
        folder = self.folders.get(address)
        if folder is None:
            raise DemoBuildError(f"{self.page.url} links to {url}, which is not in the copy.")
        where = self.up + (f"{folder}/" if folder else "")
        return (where or "./") + (f"#{fragment}" if fragment else "")


def _replace(pattern: str, new: str, html: str) -> str:
    """Replace one thing that must be there exactly once."""
    changed, count = re.subn(pattern, lambda _: new, html, flags=re.DOTALL)
    if count != 1:
        raise DemoBuildError(f"Expected one match for {pattern!r}, found {count}.")
    return changed


def _head(page: Page, up: str) -> str:
    title = re.search(r"<title>(.*?)</title>", page.html)
    assert title is not None  # noqa: S101 - every page extends the same layout
    address = ADDRESS + (f"{page.folder}/" if page.folder else "")
    policy = f'<meta http-equiv="Content-Security-Policy" content="{escape(POLICY)}">'
    return f"""<meta charset="utf-8">
  {policy}
  <meta name="description" content="{escape(SUMMARY)}">
  <meta property="og:type" content="website">
  <meta property="og:title" content="{title[1]}">
  <meta property="og:description" content="{escape(SUMMARY)}">
  <meta property="og:url" content="{address}">
  <meta property="og:image" content="{ADDRESS}static/share.png">
  <meta property="og:image:alt" content="A gate refuses a release that scored better">
  <meta name="twitter:card" content="summary_large_image">
  <link rel="canonical" href="{address}">
  <link rel="icon" href="{up}static/favicon-32.png" sizes="32x32" type="image/png">
  <link rel="apple-touch-icon" href="{up}static/apple-touch-icon.png">"""


def _persona(actor: str) -> str:
    """Replace the persona menu with a plain statement, and keep a theme button."""
    return f"""<div class="prefs demo-prefs">
      <p>{icon("persona")}<span>Viewing as {escape(ACTORS[actor].name).lower()}
        <span class="muted">(simulated)</span></span></p>
      <button type="button" class="quiet" data-demo-theme hidden
        data-tip="Change the colors on every page">{icon("moon")}<span>Dark theme</span></button>
    </div>"""


def _note(page: Page, folders: dict[str, str]) -> str:
    """Say what this copy is, on every page. The first page also suggests where to begin."""
    today = datetime.now(UTC)  # Times on the pages are UTC too.
    made = f"{today:%B} {today.day}, {today.year}"
    says = (
        f"<strong>This is a read-only copy</strong>, made on {made}. The lab, the queue filters "
        "and the release tests work. The other forms are off."
    )
    begin = ""
    if page.folder == "":
        case = next(url for url, folder in folders.items() if folder == "lab/missing-therapy/none")
        refusal = next(u for u, folder in folders.items() if folder == "evaluations/lenient-2.1")
        begin = f"""
  <h2>Three things to try</h2>
  <ol>
    <li><a href="{case}">Open a case with a missing record.</a> The system asks for it.</li>
    <li><a href="/lab">Break the model on purpose.</a> Open "Inject a failure" first.</li>
    <li><a href="{refusal}">See a better score refused.</a> Unsafe approvals went up too.</li>
  </ol>"""
    return f"""<section class="demo-note" aria-label="About this copy">
  <p>{says} <a href="{REPOSITORY}#run-it">Run the full application</a></p>
  <noscript><p>The lab, the filters and the release tests need JavaScript here.</p></noscript>
  {begin}
</section>
<main id="main\""""


def convert(page: Page, folders: dict[str, str]) -> str:
    """Return the file for one page."""
    depth = page.folder.count("/") + 1 if page.folder else 0
    # A host shows the "not found" page at any address, so its links cannot be relative.
    up = urlsplit(ADDRESS).path if page.folder == "404" else "../" * depth
    html = page.html
    html = _replace(r'\s*<meta name="htmx-config"[^>]*>', "", html)
    html = _replace(r'\s*<script src="/static/htmx.min.js" defer></script>', "", html)
    html = _replace(r'<form class="prefs".*?</form>', _persona(page.actor), html)
    html = _replace(
        r'<link rel="stylesheet" href="/static/app.css">',
        '<link rel="stylesheet" href="/static/app.css">\n'
        '  <link rel="stylesheet" href="/static/demo.css">\n'
        '  <script src="/static/demo.js" defer blocking="render"></script>',
        html,
    )
    html = _replace(r'<main id="main"', _note(page, folders), html)
    # The labels file is made on request, so there is nothing to download here.
    html = re.sub(r'\s*<a href="/labeling/export">.*?</a>', "", html)
    html = re.sub(
        r"Switch persona at the top of the page to ([^<]*?)\.", r"In the full app, use \1.", html
    )
    if page.folder.startswith("lab/"):
        html = _replace(r'<a href="/">(?=<svg[^>]*>(?:(?!</svg>).)*</svg>Back to queue)',
                        '<a href="/lab">', html)  # fmt: skip
        html = _replace("Back to queue", "Back to the lab", html)
        html = _replace(' aria-current="page"', "", html)
        html = _replace('"/lab" data-tip', '"/lab" aria-current="page" data-tip', html)

    rewriter = _Rewriter(page, folders, up)
    rewriter.feed(html)
    rewriter.close()
    return _replace('<meta charset="utf-8">', _head(page, up), "".join(rewriter.out))


def build(target: Path) -> int:
    """Write the whole copy to an empty folder and return the number of pages."""
    pages = collect()
    folders = {page.url: page.folder for page in pages}
    for page in pages:
        name = "404.html" if page.folder == "404" else f"{page.folder}/index.html".lstrip("/")
        file = target / name
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(convert(page, folders), encoding="utf-8", newline="\n")
    shutil.copytree(STATIC, target / "static", ignore=shutil.ignore_patterns("htmx.min.js"))
    shutil.copytree(ASSETS, target / "static", dirs_exist_ok=True)
    return len(pages)


def _replace_folder(target: Path, fresh: Path, scratch: Path) -> None:
    """Swap in the new copy. If anything stops this, the old copy is still in place."""
    if target.exists():
        unknown = {p.name for p in target.iterdir()} - {p.name for p in fresh.iterdir()}
        if unknown:
            names = ", ".join(sorted(unknown)[:3])
            raise DemoBuildError(f"{target} holds other files ({names}). Choose another folder.")
        target.rename(scratch / "old")
    fresh.rename(target)


def main() -> int:
    target = Path(sys.argv[1] if len(sys.argv) > 1 else ROOT / "demo-site").resolve()
    target.parent.mkdir(parents=True, exist_ok=True)
    # Build beside the target first, so a failed build never leaves half a copy.
    with tempfile.TemporaryDirectory(dir=target.parent) as name:
        fresh = Path(name) / "new"
        fresh.mkdir()
        count = build(fresh)
        try:
            _replace_folder(target, fresh, Path(name))
        except (DemoBuildError, OSError) as error:
            print(f"Nothing was changed: {error}", file=sys.stderr)
            return 2
    print(f"{count} pages written to {target}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
