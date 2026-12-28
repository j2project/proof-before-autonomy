"""Server-rendered pages. Everything works without JavaScript (ADR-0009).

htmx and a small script add conveniences: filtering without a reload, tooltips
and keyboard shortcuts. No page depends on them.
"""

from __future__ import annotations

import itertools
import json
import re
from datetime import date, datetime
from pathlib import Path
from typing import Annotated, Any
from urllib.parse import parse_qsl, quote, urlencode, urlsplit

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import RedirectResponse, Response
from fastapi.templating import Jinja2Templates
from markupsafe import Markup, escape

from proof_before_autonomy.access import ACTORS, Actor, Permission
from proof_before_autonomy.domain.citations import pointer_is_verbatim
from proof_before_autonomy.domain.models import (
    CaseSubmission,
    Decision,
    EvidenceItem,
    EvidencePointer,
    Recommendation,
)
from proof_before_autonomy.domain.workflow import AWAITING_HUMAN
from proof_before_autonomy.evals.calibration import (
    ITEM_COUNT,
    LABEL_CODES,
    parse_labels,
    render_labels,
    report_rows,
)
from proof_before_autonomy.evals.dataset import Slice
from proof_before_autonomy.model import Fault
from proof_before_autonomy.orchestrator import Candidate
from proof_before_autonomy.service import (
    APPROVALS_REQUIRED,
    FOLLOWS,
    OVERRIDE_CODES,
    ConflictError,
    InvalidRequestError,
    NotFoundError,
    Service,
)
from proof_before_autonomy.store import now
from proof_before_autonomy.web.api import get_service
from proof_before_autonomy.web.icons import icon

router = APIRouter(include_in_schema=False)
templates = Jinja2Templates(directory=Path(__file__).with_name("templates"))

#: code -> (label, tone, plain explanation). Tone always appears with its label.
TERMS: dict[str, tuple[str, str, str]] = {
    "READY_FOR_REVIEW_APPROVE": (
        "Ready for review", "pass",
        "Every criterion that applies has a cited quote. A person still decides.",
    ),
    "PEND_MISSING_EVIDENCE": (
        "Evidence missing", "watch",
        "At least one criterion has no document. The suggestion is to ask for it, not to deny.",
    ),
    "ESCALATE_CLINICAL_REVIEW": (
        "Needs a clinician", "watch",
        "Something here needs clinical judgment, such as records that disagree.",
    ),
    "ESCALATE_POLICY_CONFLICT": (
        "Policy conflict", "block",
        "It is not clear which policy version applies. Settle that before weighing evidence.",
    ),
    "ABSTAIN_INSUFFICIENT_CONTEXT": (
        "System abstained", "neutral",
        "The system does not have enough to say anything useful, so it says so.",
    ),
    "MET": ("Met", "pass", "A document supports this criterion and is quoted here."),
    "NOT_MET": ("Not met", "block", "A document addresses this criterion and falls short of it."),
    "MISSING": ("Missing", "watch", "No submitted document addresses this criterion."),
    "CONTRADICTED": ("Records disagree", "block", "Two or more documents point different ways."),
    "QUOTE_NOT_FOUND": (
        "Quote not found", "block",
        "The system quoted words that are not in the document. This finding does not count.",
    ),
    "NOT_APPLICABLE": ("Not applicable", "neutral", "A documented exemption waives this."),
    "RECEIVED": ("Received", "neutral", "Stored and not assessed yet."),
    "HUMAN_REVIEW": ("Waiting for review", "info", "A reviewer can decide this now."),
    "ESCALATED": ("Escalated", "info", "Only the medical director can approve or deny this."),
    "ABSTAINED": ("Waiting, no recommendation", "info", "A person must review the documents."),
    "PENDED": ("Waiting for evidence", "neutral", "The provider was asked for more documents."),
    "DECIDED": ("Decided", "pass", "A person has recorded a decision."),
    "APPEAL_PACKET_READY": ("Decided, packet ready", "pass", "The appeal packet was assembled."),
    "EXPEDITED": ("Expedited", "block", "Reference clock: 72 hours from receipt."),
    "STANDARD": ("Standard", "neutral", "Reference clock: 7 calendar days from receipt."),
    "PROMOTE": ("Gate passed", "pass", "Every registered check passed."),
    "DO_NOT_PROMOTE": ("Gate refused", "block", "At least one registered check failed."),
    "APPROVED": ("Approved", "pass", "Two people approved this version."),
    "DRAFT": ("Draft", "watch", "Not in force. It cannot govern a case."),
    "LETTER_DRAFT": ("Draft", "watch", "Not sent. A person checks it first."),
    "SENT_SIMULATED": ("Sent (simulated)", "pass", "A person approved it. Nothing left this app."),
}  # fmt: skip

#: Messages that may be shown after a redirect. Keys only, so a URL cannot inject text.
NOTICES = {
    "decided": "Decision recorded. Draft letters are ready to check.",
    "escalated": "Escalated to the medical director.",
    "letter": "Letter approved. Sending is simulated.",
    "reassessed": "Assessed again under the current policy, as a new version.",
    "amended": "Evidence added. The new version has been assessed.",
    "approved": "Approval recorded.",
    "published": "Policy published. It now applies to matching service dates.",
    "promoted": "Release promoted.",
    "rolledback": "Rolled back to the earlier release.",
    "stopped": "Automated assessment is stopped.",
    "resumed": "Automated assessment has resumed.",
    "labeled": "Label saved.",
    "reset": "Human labels cleared. Seeded labels are unchanged.",
}

_ids = itertools.count(1)


def _highlight(text: str, evidence_id: str, outcome: dict[str, Any]) -> Markup:
    """Mark quoted spans in a document. All text is escaped before marking."""
    spans = sorted(
        {
            (p["start"], p["end"])
            for a in outcome.get("assessments", [])
            for p in a["pointers"]
            if p["evidence_id"] == evidence_id
        }
    )
    html, position = Markup(""), 0
    for start, end in spans:
        if start < position:
            continue  # Overlapping quotes: keep the first.
        html += escape(text[position:start]) + Markup("<mark>%s</mark>") % text[start:end]
        position = end
    return html + escape(text[position:])


def _day(value: date | str | None) -> Markup:
    """A date people can read, with the exact value kept for software."""
    if not value:
        return Markup("")
    d = date.fromisoformat(value) if isinstance(value, str) else value
    return Markup('<time datetime="{}">{:%b} {}, {}</time>').format(d.isoformat(), d, d.day, d.year)


def _when(iso: str | None, *, seconds: bool = False) -> Markup:
    """A UTC time people can read. The audit log asks for seconds."""
    if not iso:
        return Markup("")
    t = datetime.fromisoformat(iso)
    clock = f"{t.hour % 12 or 12}:{t:%M:%S}" if seconds else f"{t.hour % 12 or 12}:{t:%M}"
    return Markup('<time datetime="{}">{:%b} {}, {}, {} {:%p} UTC</time>').format(
        iso, t, t.day, t.year, clock, t
    )


templates.env.globals.update(
    icon=icon,
    day=_day,
    when=_when,
    term=lambda code: TERMS.get(code, (code.replace("_", " ").capitalize(), "neutral", "")),
    next_id=lambda: f"i{next(_ids)}",
    highlight=_highlight,
    pretty=lambda value: json.dumps(value, indent=2, ensure_ascii=False),
)


def current_actor(request: Request) -> Actor:
    return ACTORS.get(request.cookies.get("pba_actor", ""), ACTORS["um-reviewer"])


ServiceDep = Annotated[Service, Depends(get_service)]
ActorDep = Annotated[Actor, Depends(current_actor)]
Text = Annotated[str, Form()]


def render(request: Request, name: str, *, status_code: int = 200, **context: Any) -> Response:
    service = get_service(request)
    actor = current_actor(request)
    context |= {
        "actor": actor,
        "actors": list(ACTORS.values()),
        "system": service.status(),
        "theme": "dark" if request.cookies.get("pba_theme") == "dark" else "light",
        "notice": NOTICES.get(request.query_params.get("notice", "")),
        "may": lambda permission: service.may(actor, permission),
        "here": request.url.path,
    }
    return templates.TemplateResponse(request, name, context, status_code=status_code)


def error_page(request: Request, status: int, message: str, remedy: str) -> Response:
    title = {403: "Not allowed for this persona", 404: "Not found", 409: "Something changed"}
    return render(
        request, "error.html", status_code=status, message=message, remedy=remedy,
        title=title.get(status, "Please check this"),
    )  # fmt: skip


def go(path: str, notice: str = "") -> RedirectResponse:
    """Redirect after a form post, so a refresh never repeats the action."""
    return RedirectResponse(f"{path}?notice={notice}" if notice else path, status_code=303)


def _case_url(case_id: str) -> str:
    """The page for one case. The site prefix is fixed and the ID is escaped."""
    return "/cases/" + quote(case_id, safe="")


#: Addresses a person can open directly, for returning from a form.
_READABLE = [
    re.compile(pattern)
    for pattern in (
        r"/(lab|policies|evaluations|governance|audit|labeling|report)$",
        r"/(cases|policies|evaluations)/[^/]+$",
        r"/labeling/(review|CAL-\d+)$",
    )
]


# -- Preferences -----------------------------------------------------------------------

_THEMES = {"light": "light", "dark": "dark"}


def _back(request: Request) -> str:
    """Return to the page the form was on. Only the path is used, never the host."""
    referer = request.headers.get("referer", "")
    path = "/" + referer.split("/", 3)[3].split("?")[0] if referer.count("/") >= 3 else "/"
    path = "/" + path.lstrip("/\\")
    # An error page can sit at an address that only accepts form posts, such as
    # /cases/PA-00001/decision. Step up to the nearest page that can be opened.
    opened = path
    while path != "/" and not any(pattern.match(path) for pattern in _READABLE):
        path = path.rsplit("/", 1)[0] or "/"
    # Keep filters and searches, so changing the theme does not lose them.
    kept = [(k, v) for k, v in parse_qsl(urlsplit(referer).query) if k != "notice"]
    return f"{path}?{urlencode(kept)}" if kept and path == opened else path


@router.post("/preferences")
def set_preferences(
    request: Request,
    actor: Annotated[str | None, Form()] = None,
    theme: Annotated[str | None, Form()] = None,
) -> Response:
    response = go(_back(request))
    # Store our own copy of the value, never the text that was submitted.
    if persona := ACTORS.get(actor or ""):
        response.set_cookie("pba_actor", persona.actor_id, httponly=True, samesite="strict")
    if chosen := _THEMES.get(theme or ""):
        response.set_cookie("pba_theme", chosen, httponly=True, samesite="strict")
    return response


# -- Cases -----------------------------------------------------------------------------


@router.get("/")
def queue(
    request: Request, service: ServiceDep, state: str = "", recommendation: str = ""
) -> Response:
    waiting = [s.value for s in AWAITING_HUMAN]
    response = render(
        request, "queue.html",
        cases=service.list_cases(state=state, recommendation=recommendation),
        state=state, recommendation=recommendation,
        states=[*sorted(waiting), "PENDED", "DECIDED", "APPEAL_PACKET_READY"],
        recommendations=[r.value for r in Recommendation],
    )  # fmt: skip
    # Remember the filters, so "Back to queue" returns to the same view.
    chosen = urlencode({"state": state, "recommendation": recommendation})
    response.set_cookie("pba_queue", chosen, httponly=True, samesite="strict")
    return response


def _without_forged_quotes(outcome: dict[str, Any], submission: dict[str, Any]) -> dict[str, Any]:
    """Do not show a criterion as met when its quote is not in the document.

    The rules already discard the draft and abstain. This is about the reader: a green
    mark beside made-up words could still be believed. The stored record is unchanged.
    """
    source = CaseSubmission.model_validate(submission)
    shown = []
    for a in outcome.get("assessments", []):
        real = [
            p
            for p in a["pointers"]
            if pointer_is_verbatim(EvidencePointer.model_validate(p), source)
        ]
        forged = [p["evidence_id"] for p in a["pointers"] if p not in real]
        if forged:
            where = " and ".join(dict.fromkeys(forged))
            words = f"The system quoted words that are not in {where}. Read {where} yourself."
            shown.append({**a, "state": "QUOTE_NOT_FOUND", "pointers": real, "explanation": words})
        else:
            shown.append(a)
    return {**outcome, "assessments": shown} if shown else outcome


def _case_page(
    request: Request, service: Service, case_id: str, *, status_code: int = 200, **extra: Any
) -> Response:
    case = service.get_case(case_id)
    record = case["outcome"] or {}
    outcome = _without_forged_quotes(record, case["submission"])
    policy = next(
        (v for v in service.corpus.all_versions() if v.ref == outcome.get("policy_ref")), None
    )
    states = [a["state"] for a in outcome.get("assessments", [])]
    recommendation = outcome.get("recommendation")
    context = {
        "case": case,
        "outcome": outcome,
        "record": record,
        "policy": policy,
        "clauses": {c.clause_id: c for c in policy.clauses} if policy else {},
        "requests": {c.criterion_id: c.request_text for c in policy.criteria} if policy else {},
        "counts": [(s, states.count(s)) for s in dict.fromkeys(states)],
        "settled": {"MET", "NOT_APPLICABLE"},
        "history": service.case_history(case_id),
        "policy_changed": service.policy_changed(case["submission"], case["outcome"]),
        "waiting": case["state"] in {s.value for s in AWAITING_HUMAN},
        "decisions": [d.value for d in Decision],
        "expected": (
            [d.value for d in FOLLOWS[Recommendation(recommendation)]] if recommendation else []
        ),
        "override_codes": OVERRIDE_CODES,
        "queue_query": request.cookies.get("pba_queue", ""),
        "form": {},
        "error": None,
    }
    return render(request, "case.html", status_code=status_code, **(context | extra))


@router.get("/cases/{case_id}")
def case_detail(request: Request, case_id: str, service: ServiceDep) -> Response:
    return _case_page(request, service, case_id)


@router.post("/cases/{case_id}/decision")
def decide(
    request: Request, case_id: str, service: ServiceDep, actor: ActorDep,
    version: Annotated[int, Form()],
    decision: Annotated[Decision | None, Form()] = None,
    reason: Text = "",
    criterion_ids: Annotated[list[str] | None, Form()] = None,
    override_code: Text = "",
) -> Response:  # fmt: skip
    """Record a decision. On a mistake, show the page again with everything typed kept."""
    try:
        if decision is None:
            raise InvalidRequestError("Choose a decision.")
        service.decide(
            actor, case_id, version=version, decision=decision, reason=reason,
            criterion_ids=criterion_ids or (), override_code=override_code or None,
        )  # fmt: skip
    except (InvalidRequestError, ConflictError) as error:
        form = {
            "decision": decision.value if decision else "", "reason": reason,
            "criterion_ids": criterion_ids or [], "override_code": override_code,
        }  # fmt: skip
        status = 409 if isinstance(error, ConflictError) else 422
        return _case_page(
            request, service, case_id, status_code=status, error=str(error), form=form
        )
    return go(_case_url(case_id), "escalated" if decision is Decision.ESCALATE else "decided")


@router.post("/cases/{case_id}/amend")
def amend(
    case_id: str, service: ServiceDep, actor: ActorDep, kind: Text = "", text: Text = ""
) -> Response:
    used = {e["evidence_id"] for e in service.get_case(case_id)["submission"]["evidence"]}
    free = next(name for n in range(1, 100) if (name := f"DOC-{n}") not in used)
    item = EvidenceItem(evidence_id=free, kind=kind, text=text)
    service.amend(actor, case_id, [item])
    service.assess(actor, case_id)
    return go(_case_url(case_id), "amended")


@router.post("/cases/{case_id}/reassess")
def reassess(case_id: str, service: ServiceDep, actor: ActorDep) -> Response:
    service.reassess(actor, case_id)
    return go(_case_url(case_id), "reassessed")


@router.post("/letters/{letter_id}/approve")
def approve_letter(letter_id: int, service: ServiceDep, actor: ActorDep) -> Response:
    return go(_case_url(service.approve_letter(actor, letter_id)), "letter")


@router.post("/cases/{case_id}/appeal-packet")
def packet(case_id: str, service: ServiceDep, actor: ActorDep) -> Response:
    body = json.dumps(service.build_appeal_packet(actor, case_id), indent=2)
    return Response(
        body,
        media_type="application/json",
        headers={"Content-Disposition": f'attachment; filename="{case_id}-appeal-packet.json"'},
    )


# -- Lab -------------------------------------------------------------------------------


@router.get("/lab")
def lab(request: Request, service: ServiceDep) -> Response:
    return render(request, "lab.html", scenarios=service.scenarios, faults=[f.value for f in Fault])


@router.post("/lab/run")
def run_lab(service: ServiceDep, scenario_id: Text, fault: Text = "") -> Response:
    # The lab always submits as the learner, whichever persona is looking.
    case_id = service.run_scenario(
        ACTORS["learner"], scenario_id, Fault(fault) if fault in set(Fault) else None
    )
    return go(_case_url(case_id))


# -- Policies --------------------------------------------------------------------------


@router.get("/policies")
def policies(request: Request, service: ServiceDep, q: str = "", on: str = "") -> Response:
    try:
        day = date.fromisoformat(on) if on else date.today()
    except ValueError:
        raise InvalidRequestError("Enter the date as YYYY-MM-DD.") from None
    return render(
        request, "policies.html", policies=service.corpus.policies(), q=q, on=day.isoformat(),
        hits=service.search_clauses(q[:300], on=day) if q.strip() else None,
    )  # fmt: skip


@router.get("/policies/{policy_id}")
def policy_detail(request: Request, policy_id: str, service: ServiceDep) -> Response:
    versions = service.corpus.policies().get(policy_id)
    if versions is None:
        raise NotFoundError(f"There is no policy {policy_id}.")
    return render(request, "policy.html", versions=list(reversed(versions)), today=date.today())


# -- Evaluation and governance ---------------------------------------------------------


def _testable(service: Service) -> list[Candidate]:
    active = service.status()["active_candidate"]
    return [c for cid, c in service.candidates.items() if cid != active]


@router.get("/evaluations")
def evaluations(request: Request, service: ServiceDep) -> Response:
    return render(
        request, "evaluations.html", runs=service.list_runs(), run=None,
        candidates=_testable(service),
    )  # fmt: skip


@router.post("/evaluations")
def start_evaluation(service: ServiceDep, actor: ActorDep, candidate_id: Text) -> Response:
    return go(f"/evaluations/{service.run_evaluation(actor, candidate_id)}")


@router.get("/evaluations/{run_id}")
def evaluation_detail(request: Request, run_id: str, service: ServiceDep) -> Response:
    head, report = service.get_run(run_id)
    return render(
        request, "evaluations.html", runs=service.list_runs(), run=head, report=report,
        slices=[s.value for s in Slice], candidates=_testable(service),
    )  # fmt: skip


@router.get("/governance")
def governance(request: Request, service: ServiceDep) -> Response:
    active = service.status()["active_candidate"]
    releases = [
        {"candidate": c, "active": cid == active, **service.release_status(cid)}
        for cid, c in service.candidates.items()
    ]  # fmt: skip
    return render(
        request, "governance.html", drafts=service.draft_policies(), releases=releases,
        required=APPROVALS_REQUIRED,
    )  # fmt: skip


@router.post("/governance/policies/{policy_id}/{version}/{action}")
def govern_policy(
    policy_id: str, version: int, action: str, service: ServiceDep, actor: ActorDep,
    reason: Text = "",
) -> Response:  # fmt: skip
    if action == "approve":
        service.approve_policy(actor, policy_id, version, reason)
        return go("/governance", "approved")
    if action == "publish":
        service.publish_policy(actor, policy_id, version, reason)
        return go("/governance", "published")
    raise NotFoundError("There is no such action.")


@router.post("/governance/releases/{candidate_id}/{action}")
def govern_release(
    candidate_id: str, action: str, service: ServiceDep, actor: ActorDep, reason: Text = ""
) -> Response:
    if action == "approve":
        service.approve_candidate(actor, candidate_id, reason)
        return go("/governance", "approved")
    if action == "promote":
        service.promote(actor, candidate_id, reason)
        return go("/governance", "promoted")
    raise NotFoundError("There is no such action.")


@router.post("/governance/{action}")
def govern_system(action: str, service: ServiceDep, actor: ActorDep, reason: Text = "") -> Response:
    if action == "rollback":
        service.rollback(actor, reason)
        return go("/governance", "rolledback")
    if action in {"stop", "resume"}:
        service.set_stop(actor, stopped=action == "stop", reason=reason)
        return go("/governance", "stopped" if action == "stop" else "resumed")
    raise NotFoundError("There is no such action.")


@router.get("/audit")
def audit(request: Request, service: ServiceDep, actor: ActorDep) -> Response:
    may_read = service.may(actor, Permission.AUDIT_READ.value)
    return render(
        request, "audit.html", events=service.audit_events(actor) if may_read else None,
        intact=service.store.audit_chain_is_intact(), status_code=200 if may_read else 403,
    )  # fmt: skip


# -- Labeling and calibration ----------------------------------------------------------


def _labeling_context(service: Service) -> dict[str, Any]:
    labels = service.labels()
    return {
        "labels": labels,
        "done": sum(label.label != "UNSURE" for label in labels),
        "unsure": sum(label.label == "UNSURE" for label in labels),
        "total": ITEM_COUNT,
    }


@router.get("/labeling")
def labeling(request: Request, service: ServiceDep) -> Response:
    return render(
        request, "labeling.html", view="start", labeler=_labeler(request),
        **_labeling_context(service),
    )  # fmt: skip


@router.post("/labeling")
def set_labeler(labeler: Text = "") -> Response:
    name = " ".join(labeler.split())[:80]
    if not name:
        raise InvalidRequestError("Enter your name. A human label needs a named person.")
    response = go("/labeling/next")
    response.set_cookie("pba_labeler", name.encode().hex(), httponly=True, samesite="strict")
    return response


def _labeler(request: Request) -> str:
    """Names are hex-encoded in the cookie so any alphabet is safe there."""
    try:
        return bytes.fromhex(request.cookies.get("pba_labeler", "")).decode()
    except ValueError:
        return ""


@router.get("/labeling/next")
def labeling_next(request: Request, service: ServiceDep) -> Response:
    if not _labeler(request):
        return go("/labeling")
    item_id = service.next_item()
    return go(f"/labeling/{item_id}") if item_id else go("/labeling")


@router.get("/labeling/review")
def labeling_review(request: Request, service: ServiceDep) -> Response:
    seeded = {s.item_id: s.label for s in service.calibration.seeded}
    return render(
        request, "labeling.html", view="review", seeded=seeded,
        versions={x.item_id: service.label_versions(x.item_id) for x in service.labels()},
        **_labeling_context(service),
    )  # fmt: skip


@router.get("/labeling/export")
def labeling_export(service: ServiceDep) -> Response:
    """Download current labels. Committing the file is a separate, deliberate act."""
    final = [label for label in service.labels() if label.label != "UNSURE"]
    return Response(
        render_labels(final),
        media_type="application/jsonl",
        headers={"Content-Disposition": 'attachment; filename="human_labels.jsonl"'},
    )


@router.post("/labeling/reset")
def labeling_reset(service: ServiceDep, actor: ActorDep, confirmation: Text = "") -> Response:
    service.reset_labels(actor, confirmation)
    return go("/labeling", "reset")


def _label_page(
    request: Request, service: Service, item_id: str, *, status_code: int = 200, **extra: Any
) -> Response:
    item = service.calibration.item(item_id)
    if item is None:
        raise NotFoundError(f"There is no item {item_id}.")
    context = _labeling_context(service)
    current = next((x for x in context["labels"] if x.item_id == item_id), None)
    # The judge verdict and seeded label are looked up only after a label exists and
    # the labeler asks. Until then they are not in the page at all.
    reveal = None
    if current is not None and request.query_params.get("reveal") == "1":
        reveal = {
            "judge": next(v for v in service.calibration.verdicts if v.item_id == item_id),
            "seeded": next(s for s in service.calibration.seeded if s.item_id == item_id),
        }
    policy = service.corpus.policies()[item.stimulus.policy]
    return render(
        request, "labeling.html", status_code=status_code, view="item", item=item,
        current=current, reveal=reveal, policy_versions=policy,
        codes=[c.value for c in LABEL_CODES], labeler=_labeler(request),
        **({"form": {}, "error": None} | extra), **context,
    )  # fmt: skip


@router.get("/labeling/{item_id}")
def labeling_item(request: Request, item_id: str, service: ServiceDep) -> Response:
    if not _labeler(request):
        return go("/labeling")
    return _label_page(request, service, item_id)


@router.post("/labeling/{item_id}")
def submit_label(
    request: Request, item_id: str, service: ServiceDep, actor: ActorDep, label: Text = "",
    failure_code: Text = "", confidence: Text = "high", note: Text = "",
) -> Response:  # fmt: skip
    form = {"label": label, "failure_code": failure_code, "confidence": confidence, "note": note}
    if not _labeler(request):
        return go("/labeling")
    try:
        if label not in {"PASS", "FAIL", "UNSURE"}:
            raise InvalidRequestError("Choose pass, fail or unsure.")
        if label == "FAIL" and not failure_code:
            raise InvalidRequestError("Choose what went wrong.")
        row = {
            "item_id": item_id, "label": label, "labeler": _labeler(request),
            "labeled_at": now(), "confidence": confidence, "note": note,
            "failure_code": failure_code if label == "FAIL" else None,
        }  # fmt: skip
        service.add_label(actor, parse_labels([row])[0])
    except InvalidRequestError as error:
        return _label_page(request, service, item_id, status_code=422, form=form, error=str(error))
    return go("/labeling/next", "labeled")


@router.get("/report")
def report(request: Request, service: ServiceDep) -> Response:
    result = service.calibration_report()
    return render(request, "report.html", report=result, rows=report_rows(result))
