"""FHIR-shaped intake and response.

This maps a small subset inspired by the HL7 Da Vinci Prior Authorization Support
guide onto the domain model. It is not a conformant implementation: resources are
checked only for the fields used here, no profile or terminology is validated, and
responses mark status in plain fields instead of the guide's review-action extension.
"""

from __future__ import annotations

import base64
import binascii
import re
from typing import Any

from pydantic import ValidationError

from proof_before_autonomy.domain.models import CaseSubmission

SERVICE_SYSTEM = "urn:example:synthetic-service-codes"
POLICY_VERSION_URL = "urn:example:cited-policy-version"
_NOT_CONFORMANT = "Reference demonstration. Not a conformant or certified FHIR implementation."


class BundleError(ValueError):
    """The bundle cannot be read. ``path`` says where, in FHIRPath-like terms."""

    def __init__(self, path: str, problem: str) -> None:
        self.path = path
        super().__init__(f"{path}: {problem}")


def _get(resource: Any, path: str, *keys: str | int) -> Any:
    """Follow keys into JSON, raising a located error when something is absent."""
    here = path
    for key in keys:
        # Checked by type, because "abc"[0] would otherwise pass for a list entry.
        usable = isinstance(resource, list if isinstance(key, int) else dict)
        here += f"[{key}]" if isinstance(key, int) else f".{key}"
        try:
            resource = resource[key] if usable else None
        except (KeyError, IndexError):
            resource = None
        if resource is None:
            raise BundleError(here, "is required")
    return resource


def _objects(value: Any, path: str) -> list[dict[str, Any]]:
    """Require a list of JSON objects."""
    if not isinstance(value, list):
        raise BundleError(path, "must be a list")
    for i, entry in enumerate(value):
        if not isinstance(entry, dict):
            raise BundleError(f"{path}[{i}]", "must be an object")
    return value


def _document_text(document: dict[str, Any], path: str) -> str:
    """Read every attachment. Skipping one could hide the record that disagrees."""
    parts = []
    contents = _objects(_get(document, path, "content"), f"{path}.content")
    if not contents:
        raise BundleError(f"{path}.content", "must not be empty")
    for i, content in enumerate(contents):
        here = f"{path}.content[{i}]"
        encoded = _get(content, here, "attachment", "data")
        try:
            parts.append(base64.b64decode(encoded, validate=True).decode("utf-8"))
        except (binascii.Error, UnicodeDecodeError, TypeError, ValueError):
            raise BundleError(f"{here}.attachment.data", "must be base64 UTF-8 text") from None
    return "\n".join(parts)


_NEGATIVE = re.compile(r"\W*(?:no|not|none|never|false|unknown|declined|n/a)\b", re.IGNORECASE)


def _answer_line(question: str, answer: dict[str, Any], path: str) -> str:
    values = [v for k, v in answer.items() if k.startswith("value")]
    if len(values) != 1 or not isinstance(values[0], str | int | float | bool):
        raise BundleError(path, "must have one simple value")
    value = values[0]
    if value is True:
        return f"{question} (answer: yes)."
    # Joining "Screening is complete" and "false" would read as a positive statement.
    if value is False or _NEGATIVE.match(str(value)):
        return f"Not confirmed: {question}."
    return f"{question} {value}."


def _answers_text(response: dict[str, Any], path: str) -> str:
    """Flatten questionnaire answers to text, so they are read like any document."""
    lines = []
    for i, item in enumerate(_objects(_get(response, path, "item"), f"{path}.item")):
        here = f"{path}.item[{i}]"
        if "item" in item:
            raise BundleError(f"{here}.item", "is not supported. Send a flat list of questions")
        question = str(item.get("text", item.get("linkId", "Question"))).rstrip(" .?:")
        for j, answer in enumerate(_objects(_get(item, here, "answer"), f"{here}.answer")):
            lines.append(_answer_line(question, answer, f"{here}.answer[{j}]"))
    return "\n".join(lines)


def parse_bundle(bundle: dict[str, Any]) -> CaseSubmission:
    """Convert a request Bundle into a submission, or raise ``BundleError``."""
    if bundle.get("resourceType") != "Bundle":
        raise BundleError("Bundle.resourceType", "must be Bundle")
    if bundle.get("type") != "collection":
        raise BundleError("Bundle.type", "must be collection")
    entries = _objects(_get(bundle, "Bundle", "entry"), "Bundle.entry")
    if not entries:
        raise BundleError("Bundle.entry", "must not be empty")
    resources: dict[str, dict[str, Any]] = {}
    for i, e in enumerate(entries):
        resource = _get(e, f"Bundle.entry[{i}]", "resource")
        if not isinstance(resource, dict):
            raise BundleError(f"Bundle.entry[{i}].resource", "must be an object")
        resources[str(_get(e, f"Bundle.entry[{i}]", "fullUrl"))] = resource
    claim = _get(entries, "Bundle.entry", 0, "resource")
    if claim.get("resourceType") != "Claim":
        raise BundleError("Bundle.entry[0].resource", "must be a Claim")
    if claim.get("use") != "preauthorization":
        raise BundleError("Claim.use", "must be preauthorization")

    def follow(path: str, reference: Any, expected: str) -> dict[str, Any]:
        found = resources.get(str(reference))
        if found is None or found.get("resourceType") != expected:
            raise BundleError(path, f"must refer to a {expected} in this Bundle")
        return dict(found)

    patient = follow("Claim.patient", _get(claim, "Claim", "patient", "reference"), "Patient")
    provider = follow(
        "Claim.provider", _get(claim, "Claim", "provider", "reference"), "Organization"
    )
    coverage = follow(
        "Claim.insurance[0].coverage",
        _get(claim, "Claim", "insurance", 0, "coverage", "reference"),
        "Coverage",
    )

    evidence: list[dict[str, str]] = []
    supporting = _objects(claim.get("supportingInfo", []), "Claim.supportingInfo")
    for i, info in enumerate(supporting):
        path = f"Claim.supportingInfo[{i}]"
        reference = _get(info, path, "valueReference", "reference")
        resource = resources.get(str(reference), {})
        kind = resource.get("resourceType")
        if kind == "DocumentReference":
            text = _document_text(resource, "DocumentReference")
            title = str(resource.get("description", "Document"))
        elif kind == "QuestionnaireResponse":
            text = _answers_text(resource, "QuestionnaireResponse")
            title = "Questionnaire answers"
        else:
            raise BundleError(path, "must refer to a DocumentReference or QuestionnaireResponse")
        evidence.append(
            {"evidence_id": str(resource.get("id", f"DOC-{i + 1}")), "kind": title, "text": text}
        )

    priority = _get(claim, "Claim", "priority", "coding", 0, "code")
    cited = next(
        (
            e.get("valueInteger")
            for e in _objects(claim.get("extension", []), "Claim.extension")
            if e.get("url") == POLICY_VERSION_URL
        ),
        None,
    )
    try:
        return CaseSubmission.model_validate(
            {
                "member_id": _get(patient, "Patient", "identifier", 0, "value"),
                "member_name": _get(patient, "Patient", "name", 0, "text"),
                "provider_id": _get(provider, "Organization", "identifier", 0, "value"),
                "provider_name": _get(provider, "Organization", "name"),
                "plan_id": _get(coverage, "Coverage", "class", 0, "value"),
                "service_code": _get(
                    claim, "Claim", "item", 0, "productOrService", "coding", 0, "code"
                ),
                "service_date": _get(claim, "Claim", "item", 0, "servicedDate"),
                "urgency": "EXPEDITED" if priority == "stat" else "STANDARD",
                "cited_policy_version": cited,
                "evidence": evidence,
            }
        )
    except ValidationError as error:
        first = error.errors(include_input=False, include_url=False)[0]
        where = ".".join(str(part) for part in first["loc"]) or "submission"
        raise BundleError(where, first["msg"]) from None


def to_bundle(submission: CaseSubmission) -> dict[str, Any]:
    """Build a request Bundle. Used for examples and round-trip tests."""

    def entry(url: str, resource: dict[str, Any]) -> dict[str, Any]:
        return {"fullUrl": url, "resource": resource}

    documents = [
        entry(
            f"urn:example:{item.evidence_id}",
            {
                "resourceType": "DocumentReference", "id": item.evidence_id, "status": "current",
                "description": item.kind,
                "content": [{"attachment": {
                    "contentType": "text/plain",
                    "data": base64.b64encode(item.text.encode()).decode(),
                }}],
            },
        )
        for item in submission.evidence
    ]  # fmt: skip
    claim: dict[str, Any] = {
        "resourceType": "Claim", "status": "active", "use": "preauthorization",
        "patient": {"reference": "urn:example:patient"},
        "provider": {"reference": "urn:example:provider"},
        "priority": {"coding": [
            {"code": "stat" if submission.urgency.value == "EXPEDITED" else "normal"}
        ]},
        "insurance": [{"sequence": 1, "focal": True,
                       "coverage": {"reference": "urn:example:coverage"}}],
        "supportingInfo": [
            {"sequence": i, "category": {"text": "Supporting document"},
             "valueReference": {"reference": d["fullUrl"]}}
            for i, d in enumerate(documents, start=1)
        ],
        "item": [{
            "sequence": 1,
            "productOrService": {"coding": [
                {"system": SERVICE_SYSTEM, "code": submission.service_code}
            ]},
            "servicedDate": submission.service_date.isoformat(),
        }],
    }  # fmt: skip
    if submission.cited_policy_version is not None:
        claim["extension"] = [
            {"url": POLICY_VERSION_URL, "valueInteger": submission.cited_policy_version}
        ]
    parties = [
        entry("urn:example:patient", {
            "resourceType": "Patient", "identifier": [{"value": submission.member_id}],
            "name": [{"text": submission.member_name}],
        }),
        entry("urn:example:provider", {
            "resourceType": "Organization", "identifier": [{"value": submission.provider_id}],
            "name": submission.provider_name,
        }),
        entry("urn:example:coverage", {
            "resourceType": "Coverage", "status": "active",
            "class": [{"type": {"text": "plan"}, "value": submission.plan_id}],
        }),
    ]  # fmt: skip
    return {
        "resourceType": "Bundle",
        "type": "collection",
        "entry": [entry("urn:example:claim", claim), *parties, *documents],
    }


def claim_response(case: dict[str, Any]) -> dict[str, Any]:
    """Describe a case as a ClaimResponse-shaped resource.

    ``outcome`` stays ``queued`` until a person decides. The system's own
    recommendation appears only as a note, never as the disposition.
    """
    # A decision on an earlier version says nothing about the evidence sent since.
    current = [d for d in case["decisions"] if d["version"] == case["version"]]
    decision = current[-1] if current else None
    verdict = decision["decision"] if decision else None
    final = verdict in {"APPROVE", "DENY"}
    outcome = case["outcome"] or {}
    disposition = (
        f"{decision['decision']}: {decision['reason']}" if decision else "Waiting for human review"
    )
    return {
        "resourceType": "ClaimResponse",
        "id": case["case_id"],
        "meta": {"versionId": str(case["version"])},
        "text": {"status": "additional", "div": _NOT_CONFORMANT},
        "status": "active",
        "use": "preauthorization",
        "outcome": "complete" if final else "queued",
        "disposition": disposition,
        "preAuthRef": case["case_id"] if verdict == "APPROVE" else None,
        "processNote": [
            {
                "number": 1,
                "text": f"System recommendation: {outcome.get('recommendation', 'none')}",
            },
            {"number": 2, "text": outcome.get("reason", "Not assessed yet")},
        ],
    }


def operation_outcome(code: str, message: str) -> dict[str, Any]:
    """FHIR's own error shape, for the FHIR-shaped endpoints."""
    return {
        "resourceType": "OperationOutcome",
        "issue": [{"severity": "error", "code": code, "diagnostics": message}],
    }
