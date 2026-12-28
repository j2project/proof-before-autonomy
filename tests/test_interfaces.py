"""HTTP pages, JSON API, FHIR-shaped endpoints and the MCP server."""

from __future__ import annotations

import asyncio
import copy
import re
from collections.abc import Iterator
from dataclasses import replace
from html import unescape
from typing import Any

import pytest
from conftest import COMPLETE, submission
from fastapi.testclient import TestClient
from mcp import Client

from proof_before_autonomy.access import ACTORS
from proof_before_autonomy.config import Settings
from proof_before_autonomy.fhir import BundleError, parse_bundle, to_bundle
from proof_before_autonomy.mcp_server import create_server
from proof_before_autonomy.service import Service
from proof_before_autonomy.store import Store
from proof_before_autonomy.web.app import create_app
from proof_before_autonomy.web.pages import _case_url

WHY = "Checked against the source documents."
READ_TOOLS = {
    "get_case", "search_policy_clauses", "get_policy_version", "list_missing_evidence",
    "draft_rationale", "run_evaluation_slice", "get_trace_summary",
}  # fmt: skip
WRITE_TOOLS = {"record_human_decision", "publish_policy", "promote_candidate"}


def as_actor(client: TestClient, actor: str) -> None:
    client.cookies.set("pba_actor", actor)


def case_named(service: Service, label: str) -> str:
    return next(str(c["case_id"]) for c in service.list_cases() if c["label"] == label)


# -- Pages -----------------------------------------------------------------------------


@pytest.mark.parametrize(
    "path",
    ["/", "/?state=PENDED", "/lab", "/policies", "/policies?q=therapy+weeks&on=2026-09-10",
     "/policies/fictional-imaging", "/evaluations", "/governance", "/labeling",
     "/labeling/review", "/labeling/export", "/report", "/api/docs"],
)  # fmt: skip
def test_pages_load(client: TestClient, path: str) -> None:
    assert client.get(path).status_code == 200


def test_every_page_states_the_boundary(client: TestClient) -> None:
    assert "Synthetic demonstration, not for production" in client.get("/").text


def test_internal_links_and_forms_lead_somewhere(client: TestClient, service: Service) -> None:
    """Crawl from the home page: no dead links, no duplicate ids, no dead popovers."""
    seen: set[str] = set()
    queue = ["/", "/lab", "/audit"]
    while queue:
        path = queue.pop()
        if path in seen:
            continue
        seen.add(path)
        response = client.get(path)
        assert response.status_code in {200, 303} or path == "/audit", path
        if "text/html" not in response.headers.get("content-type", ""):
            continue
        html = response.text
        ids = re.findall(r'\sid="([^"]+)"', html)
        assert len(ids) == len(set(ids)), path
        if not path.startswith("/api"):
            assert set(re.findall(r'popovertarget="([^"]+)"', html)) <= set(ids)
            assert set(re.findall(r'href="#([^"]+)"', html)) <= set(ids), path
        links = (unescape(h).split("#")[0] for h in re.findall(r'<a[^>]+href="(/[^"]*)"', html))
        queue += [link for link in links if link]
    assert len(seen) > 15


def test_the_reviewer_flow(client: TestClient, service: Service) -> None:
    case_id = case_named(service, "Therapy record missing")
    page = client.get(f"/cases/{case_id}").text
    assert page.index("Evidence missing") < page.index("Evidence by criterion")
    assert page.index("Evidence by criterion") < page.index("Policy and versions")

    url = f"/cases/{case_id}/decision"
    refused = client.post(url, data={"version": 1, "decision": "PEND", "reason": "no"})
    assert refused.status_code == 422
    assert 'role="alert"' in refused.text
    assert 'value="PEND" checked' in refused.text  # What was typed is kept.
    assert client.post(url, data={"version": 1, "reason": WHY}).status_code == 422
    decided = client.post(url, data={"version": 1, "decision": "PEND", "reason": WHY})
    assert decided.status_code == 303
    assert decided.headers["location"] == f"/cases/{case_id}?notice=decided"

    as_actor(client, "provider")
    data = {"kind": "Therapy record", "text": COMPLETE[1]}
    assert client.post(f"/cases/{case_id}/amend", data=data).status_code == 303
    assert "Ready for review" in client.get(f"/cases/{case_id}").text

    as_actor(client, "um-reviewer")
    client.post(url, data={"version": 2, "decision": "APPROVE", "reason": WHY})
    letter = service.get_case(case_id)["communications"][0]["id"]
    assert client.post(f"/letters/{letter}/approve").status_code == 303
    packet = client.post(f"/cases/{case_id}/appeal-packet")
    assert "attachment" in packet.headers["content-disposition"]
    assert len(packet.json()["versions"]) == 2


def test_document_text_is_escaped(client: TestClient, service: Service) -> None:
    hostile = f"<script>alert(1)</script> {COMPLETE[0]} <img src=x onerror=alert(1)>"
    learner = ACTORS["learner"]
    case_id = service.submit(learner, submission(hostile))
    service.assess(learner, case_id)
    html = client.get(f"/cases/{case_id}").text
    assert "<script>alert" not in html
    assert "<img" not in html
    assert "<mark>Qualifying diagnosis is documented</mark>" in html


def test_personas_change_what_is_possible(client: TestClient) -> None:
    assert client.get("/audit").status_code == 403
    changed = client.post(
        "/preferences", data={"actor": "governance-auditor", "theme": "dark"},
        headers={"referer": "http://testserver/audit"},
    )  # fmt: skip
    assert changed.headers["location"] == "/audit"
    page = client.get("/audit")
    assert page.status_code == 200
    assert 'data-theme="dark"' in page.text
    refused = client.post("/governance/stop", data={"reason": WHY})
    assert refused.status_code == 403
    assert "operator" in refused.text
    # Only known values are stored. Anything else sets no cookie.
    ignored = client.post("/preferences", data={"actor": "operator; Path=/", "theme": "blue"})
    assert "set-cookie" not in ignored.headers


def test_preferences_never_redirect_off_site(client: TestClient) -> None:
    for referer in ("https://evil.example//evil.example/x", "https://evil.example/\\evil.example"):
        location = client.post("/preferences", data={}, headers={"referer": referer}).headers[
            "location"
        ]
        assert location.startswith("/")
        assert not location.startswith(("//", "/\\"))
    # An ID in a redirect is escaped, so it stays one part of the path.
    assert _case_url("PA-00001") == "/cases/PA-00001"
    assert _case_url("../\\evil.example?a#b") == "/cases/..%2F%5Cevil.example%3Fa%23b"


def test_governance_pages(client: TestClient) -> None:
    as_actor(client, "builder")
    run = client.post("/evaluations", data={"candidate_id": "broad-2.0"})
    assert "gate passed" in client.get(run.headers["location"]).text
    base, policy = (
        "/governance/releases/broad-2.0",
        "/governance/policies/fictional-therapy-visits/3",
    )
    for actor in ("governance-auditor", "medical-director"):
        as_actor(client, actor)
        assert client.post(f"{base}/approve", data={"reason": WHY}).status_code == 303
        assert client.post(f"{policy}/approve", data={"reason": WHY}).status_code == 303
    as_actor(client, "policy-steward")
    assert client.post(f"{policy}/publish", data={"reason": WHY}).status_code == 303
    as_actor(client, "builder")
    assert client.post(f"{base}/promote", data={"reason": WHY}).status_code == 303
    assert "broad-2.0 (active)" in client.get("/governance").text
    assert client.post("/governance/rollback", data={"reason": WHY}).status_code == 303
    as_actor(client, "operator")
    assert client.post("/governance/stop", data={"reason": WHY}).status_code == 303
    assert "Automated assessment is stopped" in client.get("/").text
    assert client.post("/governance/resume", data={"reason": WHY}).status_code == 303
    for path in ("/governance/nope", f"{base}/nope", f"{policy}/nope"):
        assert client.post(path, data={"reason": WHY}).status_code == 404


def test_lab_faults(client: TestClient) -> None:
    data = {"scenario_id": "complete", "fault": "INVENTED_CITATION"}
    location = client.post("/lab/run", data=data).headers["location"]
    page = client.get(location).text
    assert "System abstained" in page
    assert "Draft rationale" not in page
    assert client.post("/lab/run", data={"scenario_id": "nope"}).status_code == 404


def test_labeling_is_blind_until_a_label_exists(client: TestClient) -> None:
    assert client.get("/labeling/CAL-39").headers["location"] == "/labeling"
    assert client.post("/labeling", data={"labeler": " "}).status_code == 422
    client.post("/labeling", data={"labeler": "Zoë"})
    client.get("/labeling/next")
    for path in ("/labeling/CAL-39", "/labeling/CAL-39?reveal=1"):
        html = client.get(path).text
        assert "Automated judge:" not in html
        assert "Seeded label" not in html
        assert "fluent, well-cited" not in html  # The seeded summary would give it away.
        assert "stale-policy" not in html  # So would the slice name.
    bad = client.post("/labeling/CAL-39", data={"label": "FAIL"})
    assert bad.status_code == 422
    saved = client.post("/labeling/CAL-39", data={"label": "FAIL", "failure_code": "POLICY_STALE"})
    assert saved.headers["location"].startswith("/labeling/next")
    assert "Automated judge:" not in client.get("/labeling/CAL-39").text
    revealed = client.get("/labeling/CAL-39?reveal=1").text
    assert "Automated judge: <strong>PASS</strong>, disagrees" in revealed
    assert "Zoë" in client.get("/labeling/review").text
    assert client.get("/labeling/export").text.count("\n") == 1
    assert client.post("/labeling/reset", data={"confirmation": "RESET"}).status_code == 303
    assert client.get("/labeling/CAL-99").status_code == 404


# -- Request guards --------------------------------------------------------------------


def test_security_headers_and_guards(client: TestClient) -> None:
    headers = client.get("/").headers
    assert "script-src 'self'" in headers["content-security-policy"]
    assert headers["x-content-type-options"] == "nosniff"
    evil = {"origin": "https://evil.example"}
    assert client.post("/governance/stop", data={}, headers=evil).status_code == 403
    assert client.get("/", headers={"host": "evil.example"}).status_code == 400

    def chunks() -> Iterator[bytes]:  # No Content-Length header, so only counting works.
        for _ in range(300):
            yield b"x" * 1024

    assert client.post("/api/v1/cases", content=chunks()).status_code == 413


def test_errors_are_structured_and_do_not_echo_input(client: TestClient) -> None:
    missing = client.get("/api/v1/cases/NOPE")
    assert missing.status_code == 404
    assert set(missing.json()["error"]) == {"code", "message", "remediation", "trace_id"}
    invalid = client.post("/api/v1/cases", json={"member_id": "secret-value"})
    assert invalid.status_code == 422
    assert "secret-value" not in invalid.text
    assert client.get("/nope").status_code == 404
    assert client.get("/policies?on=tomorrow").status_code == 422
    bad_actor = client.get("/api/v1/cases", headers={"X-Demo-Actor": "root"})
    assert bad_actor.status_code == 200  # Reading needs no persona, so the header is unused.


def test_unexpected_errors_reveal_nothing(
    settings: Settings, service: Service, monkeypatch: pytest.MonkeyPatch
) -> None:
    def explode(*_: object, **__: object) -> None:
        raise RuntimeError("internal detail")

    with TestClient(create_app(settings, service), raise_server_exceptions=False) as client:
        monkeypatch.setattr(service, "list_cases", explode)
        response = client.get("/api/v1/cases")
    assert response.status_code == 500
    assert "internal detail" not in response.text


# -- JSON API --------------------------------------------------------------------------


def test_api_lifecycle(client: TestClient) -> None:
    api = "/api/v1"
    body = submission(COMPLETE[0], *COMPLETE[2:]).model_dump(mode="json")
    case_id = client.post(f"{api}/cases", json=body).json()["case_id"]
    outcome = client.post(f"{api}/cases/{case_id}/evaluate").json()
    assert outcome["recommendation"] == "PEND_MISSING_EVIDENCE"
    decision = {"case_version": 1, "decision": "PEND", "reason": WHY}
    url = f"{api}/cases/{case_id}/decision"
    assert client.post(url, json=decision).status_code == 403  # The default persona is a learner.
    nurse = {"X-Demo-Actor": "um-reviewer"}
    assert client.post(url, json=decision, headers=nurse).json()["state"] == "PENDED"
    evidence = {"evidence": [{"evidence_id": "NEW", "kind": "Record", "text": COMPLETE[1]}]}
    amended = client.post(f"{api}/cases/{case_id}/amendments", json=evidence)
    assert amended.json()["recommendation"] == "READY_FOR_REVIEW_APPROVE"
    assert len(client.get(f"{api}/cases/{case_id}/history").json()) == 2
    assert client.get(f"{api}/traces/{case_id}").json()["rule_id"] == "R12"
    assert client.post(url, json=decision, headers=nurse).status_code == 409


def test_api_reads(client: TestClient) -> None:
    api = "/api/v1"
    assert len(client.get(f"{api}/policies").json()) == 6
    assert len(client.get(f"{api}/policies/fictional-imaging/versions").json()) == 2
    hits = client.get(f"{api}/policies/search", params={"q": "specialist", "on": "2026-09-10"})
    assert hits.json()[0]["clause_id"] == "IMG-2.3"
    query = {"plan_id": "SYN-PLAN-ALDERBROOK", "service_date": "2026-09-10"}
    needed = client.get(f"{api}/requirements", params=query | {"service_code": "SYN-IMG-100"})
    assert len(needed.json()["send"]) == 4
    free = client.get(f"{api}/requirements", params=query | {"service_code": "SYN-LAB-001"})
    assert free.json()["authorization_required"] is False
    gate = client.post(f"{api}/gate/decisions", json={"candidate_id": "lenient-2.1"}).json()
    assert gate["decision"] == "DO_NOT_PROMOTE"
    assert gate["reasons"]
    run = client.post(f"{api}/evals/runs", json={"candidate_id": "broad-2.0"}).json()
    assert client.get(f"{api}/evals/runs/{run['run_id']}").json()["decision"] == "PROMOTE"
    assert client.get(f"{api}/calibration").json()["source"] == "seeded"
    assert client.get(f"{api}/health").json()["audit_chain_intact"] is True
    unknown = client.post(
        f"{api}/evals/runs", json={"candidate_id": "x"}, headers={"X-Demo-Actor": "root"}
    )
    assert unknown.status_code == 422


# -- FHIR-shaped endpoints -------------------------------------------------------------


def test_bundle_round_trip() -> None:
    case = submission(cited_policy_version=1, urgency="EXPEDITED")
    assert parse_bundle(to_bundle(case)) == case


def test_fhir_submit_and_inquire(client: TestClient) -> None:
    response = client.post("/fhir/Claim/$submit", json=to_bundle(submission())).json()
    assert response["resourceType"] == "ClaimResponse"
    assert response["outcome"] == "queued"  # Ready for review is not an approval.
    assert response["preAuthRef"] is None
    client.post(
        f"/api/v1/cases/{response['id']}/decision", headers={"X-Demo-Actor": "um-reviewer"},
        json={"case_version": 1, "decision": "APPROVE", "reason": WHY},
    )  # fmt: skip
    final = client.get("/fhir/Claim/$inquire", params={"identifier": response["id"]}).json()
    assert final["outcome"] == "complete"
    assert final["preAuthRef"] == response["id"]


def test_fhir_questionnaire_answers_become_evidence(client: TestClient) -> None:
    bundle = to_bundle(submission(*COMPLETE[:3]))
    form = {
        "resourceType": "QuestionnaireResponse", "id": "QR-1", "status": "completed",
        "item": [{"linkId": "1", "text": "Contraindication screening is",
                  "answer": [{"valueString": "complete"}]}],
    }  # fmt: skip
    bundle["entry"].append({"fullUrl": "urn:example:qr", "resource": form})
    info = bundle["entry"][0]["resource"]["supportingInfo"]
    info.append({"sequence": 9, "valueReference": {"reference": "urn:example:qr"}})
    response = client.post("/fhir/Claim/$submit", json=bundle).json()
    assert "READY_FOR_REVIEW_APPROVE" in response["processNote"][0]["text"]


@pytest.mark.parametrize(
    ("change", "path"),
    [
        (lambda b: b.update(resourceType="Patient"), "Bundle.resourceType"),
        (lambda b: b.update(type="batch"), "Bundle.type"),
        (lambda b: b.update(entry=[]), "Bundle.entry"),
        (lambda b: b["entry"][0]["resource"].update(use="claim"), "Claim.use"),
        (lambda b: b["entry"].reverse(), "Bundle.entry[0].resource"),
        (lambda b: b["entry"][0]["resource"].pop("patient"), "Claim.patient"),
        (lambda b: b["entry"][0]["resource"]["patient"].update(reference="x"), "Claim.patient"),
        (lambda b: b["entry"][4]["resource"]["content"][0]["attachment"].update(data="***"),
         "DocumentReference.content[0].attachment.data"),
        (lambda b: b["entry"][1]["resource"]["identifier"][0].update(value="123"), "member_id"),
        (lambda b: b["entry"][0]["resource"]["supportingInfo"][0]["valueReference"].update(
            reference="urn:example:patient"), "Claim.supportingInfo[0]"),
    ],
)  # fmt: skip
def test_bad_bundles_name_the_problem(client: TestClient, change: Any, path: str) -> None:
    bundle = copy.deepcopy(to_bundle(submission()))
    change(bundle)
    with pytest.raises(BundleError) as caught:
        parse_bundle(bundle)
    assert caught.value.path == path
    response = client.post("/fhir/Claim/$submit", json=bundle)
    assert response.status_code == 400
    assert response.json()["resourceType"] == "OperationOutcome"


# -- MCP -------------------------------------------------------------------------------


def _mcp_service(settings: Settings, *, writes: bool, actor: str = "learner") -> Service:
    service = Service(replace(settings, mcp_writes=writes, mcp_actor=actor), Store("sqlite://"))
    service.seed(ACTORS["learner"])
    return service


def test_mcp_exposes_only_read_tools_by_default(settings: Settings) -> None:
    service = _mcp_service(settings, writes=False)
    case_id = case_named(service, "Therapy record missing")

    async def scenario() -> None:
        async with Client(create_server(service)) as client:
            tools = {t.name: t for t in (await client.list_tools()).tools}
            assert set(tools) == READ_TOOLS
            assert all(t.annotations and t.annotations.read_only_hint for t in tools.values())
            blocked = await client.call_tool("publish_policy", {})
            assert blocked.is_error

            async def call(name: str, **arguments: Any) -> dict[str, Any]:
                result = await client.call_tool(name, arguments)
                assert not result.is_error, result.content
                assert result.structured_content is not None
                return dict(result.structured_content)

            assert "untrusted" in (await call("get_case", case_id=case_id))["warning"]
            missing = await call("list_missing_evidence", case_id=case_id)
            assert "therapy record" in missing["request"][0].lower()
            assert (await call("draft_rationale", case_id=case_id))["status"] == "DRAFT"
            assert (await call("get_trace_summary", case_id=case_id))["rule"] == "R11"
            found = await call(
                "search_policy_clauses", query="therapy weeks", service_date="2026-09-10"
            )
            assert {"policy", "owner", "effective_from"} <= set(found["clauses"][0])
            policy = await call("get_policy_version", policy_id="fictional-imaging", version=1)
            assert policy["version"] == 1
            slice_ = await call(
                "run_evaluation_slice", candidate_id="lenient-2.1",
                slice_name="contradicted-evidence",
            )  # fmt: skip
            assert slice_["failures"]
            for name, arguments in (
                ("get_case", {"case_id": "NOPE"}),
                ("get_policy_version", {"policy_id": "x", "version": 1}),
                ("run_evaluation_slice", {"candidate_id": "x", "slice_name": "adversarial"}),
                (
                    "search_policy_clauses",
                    {"query": "x", "service_date": "2026-01-01", "limit": 99},
                ),
            ):
                assert (await client.call_tool(name, arguments)).is_error
            assert (await client.read_resource("policy://catalog")).contents
            assert (await client.read_resource("report://evaluation")).contents
            for prompt, values in (
                ("review_case", {"case_id": case_id}),
                ("investigate_slice", {"candidate_id": "x", "slice_name": "y"}),
            ):
                assert (await client.get_prompt(prompt, values)).messages

    asyncio.run(scenario())


def test_mcp_writes_need_role_confirmation_and_reason(settings: Settings) -> None:
    service = _mcp_service(settings, writes=True, actor="um-reviewer")
    case_id = case_named(service, "Complete request")
    decision = {"case_id": case_id, "case_version": 1, "decision": "APPROVE", "reason": WHY}
    change = {"reason": WHY, "confirm": True}

    async def scenario() -> None:
        async with Client(create_server(service)) as client:
            tools = (await client.list_tools()).tools
            assert {t.name for t in tools} == READ_TOOLS | WRITE_TOOLS
            # The model cannot choose who it is.
            assert not [t for t in tools if {"role", "actor"} & set(t.input_schema["properties"])]

            async def refused(name: str, arguments: dict[str, Any]) -> bool:
                return bool((await client.call_tool(name, arguments)).is_error)

            assert await refused("record_human_decision", decision | {"confirm": False})
            assert await refused(
                "record_human_decision", decision | {"confirm": True, "reason": ""}
            )
            publish = {"policy_id": "fictional-therapy-visits", "version": 3}
            assert await refused("publish_policy", publish | change)
            assert await refused("promote_candidate", {"candidate_id": "broad-2.0"} | change)
            assert not await refused("record_human_decision", decision | {"confirm": True})

    asyncio.run(scenario())
    assert service.get_case(case_id)["state"] == "DECIDED"


def test_mcp_refuses_an_unknown_persona(settings: Settings) -> None:
    with pytest.raises(ValueError, match="PBA_MCP_ACTOR"):
        create_server(_mcp_service(settings, writes=False, actor="root"))
