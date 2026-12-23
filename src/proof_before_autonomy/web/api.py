"""JSON API (``/api/v1``) and FHIR-shaped endpoints (``/fhir``).

Handlers translate HTTP to service calls and nothing else. Callers name a demo
persona in ``X-Demo-Actor``; without it they act as the learner, who cannot
decide, publish or promote.
"""

from __future__ import annotations

from datetime import date
from typing import Annotated, Any

from fastapi import APIRouter, Body, Depends, Header, Request
from pydantic import BaseModel, ConfigDict, Field

from proof_before_autonomy.access import ACTORS, DEFAULT_ACTOR, Actor
from proof_before_autonomy.domain.models import (
    CaseSubmission,
    Decision,
    EvidenceItem,
    Outcome,
)
from proof_before_autonomy.fhir import claim_response, parse_bundle
from proof_before_autonomy.service import InvalidRequestError, Service

router = APIRouter(prefix="/api/v1", tags=["Cases, policies and evaluation"])
fhir_router = APIRouter(prefix="/fhir", tags=["FHIR-shaped (not conformant)"])


def get_service(request: Request) -> Service:
    service: Service = request.app.state.service
    return service


def get_actor(x_demo_actor: Annotated[str | None, Header()] = None) -> Actor:
    if x_demo_actor is None:
        return DEFAULT_ACTOR
    if x_demo_actor not in ACTORS:
        raise InvalidRequestError(f"X-Demo-Actor must be one of: {', '.join(ACTORS)}.")
    return ACTORS[x_demo_actor]


ServiceDep = Annotated[Service, Depends(get_service)]
ActorDep = Annotated[Actor, Depends(get_actor)]


class _Body(BaseModel):
    model_config = ConfigDict(extra="forbid")


class DecisionBody(_Body):
    case_version: Annotated[int, Field(ge=1)]
    decision: Decision
    reason: str
    criterion_ids: list[str] = []
    override_code: str | None = None


class AmendmentBody(_Body):
    evidence: Annotated[list[EvidenceItem], Field(min_length=1, max_length=20)]


class CandidateBody(_Body):
    candidate_id: str


class CaseCreated(_Body):
    case_id: str


@router.post("/cases", status_code=201)
def create_case(body: CaseSubmission, service: ServiceDep, actor: ActorDep) -> CaseCreated:
    """Store a request. Sending the same content again returns the same case."""
    return CaseCreated(case_id=service.submit(actor, body))


@router.get("/cases")
def list_cases(
    service: ServiceDep, state: str = "", recommendation: str = ""
) -> list[dict[str, Any]]:
    return service.list_cases(state=state, recommendation=recommendation)


@router.get("/cases/{case_id}")
def get_case(case_id: str, service: ServiceDep) -> dict[str, Any]:
    return service.get_case(case_id)


@router.get("/cases/{case_id}/history")
def get_history(case_id: str, service: ServiceDep) -> list[dict[str, Any]]:
    return service.case_history(case_id)


@router.post("/cases/{case_id}/evaluate")
def evaluate_case(case_id: str, service: ServiceDep, actor: ActorDep) -> Outcome:
    """Assess the case. Repeating the call returns the stored outcome."""
    return service.assess(actor, case_id)


@router.post("/cases/{case_id}/decision")
def decide_case(
    case_id: str, body: DecisionBody, service: ServiceDep, actor: ActorDep
) -> dict[str, Any]:
    """Record a human decision on the exact version that was reviewed."""
    service.decide(
        actor, case_id, version=body.case_version, decision=body.decision, reason=body.reason,
        criterion_ids=body.criterion_ids, override_code=body.override_code,
    )  # fmt: skip
    return service.get_case(case_id)


@router.post("/cases/{case_id}/amendments", status_code=201)
def amend_case(
    case_id: str, body: AmendmentBody, service: ServiceDep, actor: ActorDep
) -> dict[str, Any]:
    """Add evidence to a pended case and assess the new version."""
    service.amend(actor, case_id, body.evidence)
    service.assess(actor, case_id)
    return service.get_case(case_id)


@router.get("/traces/{case_id}")
def get_trace(case_id: str, service: ServiceDep) -> dict[str, Any]:
    outcome = service.get_case(case_id)["outcome"] or {}
    keys = ("trace_id", "trace", "states", "rule_id", "rules_version", "candidate_id",
            "model_id", "prompt_version")  # fmt: skip
    return {"case_id": case_id, **{k: outcome.get(k) for k in keys}}


@router.get("/requirements")
def requirements(
    service: ServiceDep, plan_id: str, service_code: str, service_date: date
) -> dict[str, Any]:
    """Answer "is authorization required, and what must I send?" before submission."""
    match = service.corpus.match(plan_id, service_code, service_date)
    if not match.considered:
        return {
            "authorization_required": False,
            "reason": "No policy covers this plan and service.",
        }
    policy = match.policy
    return {
        "authorization_required": True,
        "policy_status": match.status.value,
        "policy": policy.ref if policy else None,
        "send": [c.request_text for c in policy.criteria] if policy else [],
    }


@router.get("/policies")
def list_policies(service: ServiceDep) -> list[dict[str, Any]]:
    return [
        {"policy_id": pid, "title": versions[-1].title, "versions": [v.version for v in versions]}
        for pid, versions in service.corpus.policies().items()
    ]


@router.get("/policies/search")
def search_policies(
    service: ServiceDep, q: str, on: date, plan_id: str | None = None, k: int = 5
) -> list[dict[str, Any]]:
    """Search clauses in force on a date."""
    hits = service.search_clauses(q[:300], on=on, plan_id=plan_id, k=max(1, min(k, 20)))
    return [hit.__dict__ for hit in hits]


@router.get("/policies/{policy_id}/versions")
def policy_versions(policy_id: str, service: ServiceDep) -> list[dict[str, Any]]:
    versions = service.corpus.policies().get(policy_id, [])
    return [v.model_dump(mode="json") for v in versions]


@router.post("/evals/runs", status_code=201)
def start_run(body: CandidateBody, service: ServiceDep, actor: ActorDep) -> dict[str, Any]:
    """Evaluate a candidate against the current release. Runs in about a second."""
    return read_run(service.run_evaluation(actor, body.candidate_id), service)


@router.get("/evals/runs/{run_id}")
def read_run(run_id: str, service: ServiceDep) -> dict[str, Any]:
    head, report = service.get_run(run_id)
    return {**head, "report": report.model_dump(mode="json")}


@router.post("/gate/decisions", status_code=201)
def gate_decision(body: CandidateBody, service: ServiceDep, actor: ActorDep) -> dict[str, Any]:
    """Run the evaluation and return only the gate's verdict, with reasons."""
    run_id = service.run_evaluation(actor, body.candidate_id)
    _, report = service.get_run(run_id)
    return {"run_id": run_id, "reasons": report.gate.reasons, **report.gate.model_dump(mode="json")}


@router.get("/calibration")
def calibration(service: ServiceDep) -> dict[str, Any]:
    return service.calibration_report().model_dump(mode="json")


@router.get("/health")
def health(service: ServiceDep) -> dict[str, Any]:
    """Liveness plus the two facts an operator checks first."""
    return {"audit_chain_intact": service.store.audit_chain_is_intact(), **service.status()}


@fhir_router.post("/Claim/$submit")
def fhir_submit(
    bundle: Annotated[dict[str, Any], Body()], service: ServiceDep, actor: ActorDep
) -> dict[str, Any]:
    """Accept a request Bundle and return a ClaimResponse-shaped body."""
    case_id = service.submit(actor, parse_bundle(bundle))
    service.assess(actor, case_id)
    return claim_response(service.get_case(case_id))


@fhir_router.get("/Claim/$inquire")
def fhir_inquire(identifier: str, service: ServiceDep) -> dict[str, Any]:
    """Look up a request by case ID. The HL7 guide's inquiry takes a Bundle instead."""
    return claim_response(service.get_case(identifier))
