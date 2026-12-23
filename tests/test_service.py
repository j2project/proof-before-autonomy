"""Use cases: permissions, versions, dual approval, audit, and the command line."""

from __future__ import annotations

import json

import pytest
from conftest import COMPLETE, submission
from sqlalchemy import text

from proof_before_autonomy import cli
from proof_before_autonomy.access import ACTORS, GRANTS, Permission, PermissionDeniedError, Role
from proof_before_autonomy.domain.models import Decision, EvidenceItem
from proof_before_autonomy.domain.screening import IntakeRejectedError
from proof_before_autonomy.evals.calibration import parse_labels
from proof_before_autonomy.service import (
    ConflictError,
    InvalidRequestError,
    NotFoundError,
    Service,
)

LEARNER, NURSE, DIRECTOR = (ACTORS[a] for a in ("learner", "um-reviewer", "medical-director"))
AUDITOR, BUILDER, OPERATOR = (ACTORS[a] for a in ("governance-auditor", "builder", "operator"))
STEWARD, PROVIDER = ACTORS["policy-steward"], ACTORS["provider"]
WHY = "Checked against the source documents."
MISSING_THERAPY = (COMPLETE[0], *COMPLETE[2:])


def new_case(service: Service, *sentences: str, **changes: object) -> str:
    case_id = service.submit(LEARNER, submission(*sentences, **changes))
    service.assess(LEARNER, case_id)
    return case_id


# -- Submission ------------------------------------------------------------------------


def test_resubmission_and_reassessment_are_idempotent(service: Service) -> None:
    first = new_case(service)
    outcome = service.assess(LEARNER, first)
    assert service.submit(LEARNER, submission()) == first
    assert service.assess(LEARNER, first).trace_id == outcome.trace_id
    assert len(service.list_cases()) == 1


def test_rejected_data_is_never_stored(service: Service) -> None:
    probe = "000-12-3456"
    with pytest.raises(IntakeRejectedError):
        service.submit(LEARNER, submission(f"Number {probe}"))
    assert service.list_cases() == []
    events = service.audit_events(AUDITOR)
    assert events[0]["result"] == "rejected"
    assert probe not in json.dumps(events)


# -- Decisions -------------------------------------------------------------------------


def test_a_decision_records_reason_role_and_letters(service: Service) -> None:
    case_id = new_case(service)
    service.decide(NURSE, case_id, version=1, decision=Decision.APPROVE, reason=WHY)
    case = service.get_case(case_id)
    assert case["state"] == "DECIDED"
    assert case["decisions"][0]["role"] == "um-reviewer"
    assert {c["audience"] for c in case["communications"]} == {"provider", "member"}
    assert all(c["status"] == "DRAFT" for c in case["communications"])


@pytest.mark.parametrize("reason", ["", "ok", "   short   ", "Call me on 555-010-0199 today."])
def test_reasons_must_be_specific_and_free_of_identifiers(service: Service, reason: str) -> None:
    case_id = new_case(service)
    with pytest.raises(InvalidRequestError):
        service.decide(NURSE, case_id, version=1, decision=Decision.APPROVE, reason=reason)


def test_disagreeing_with_the_system_needs_a_code(service: Service) -> None:
    case_id = new_case(service, *MISSING_THERAPY)
    with pytest.raises(InvalidRequestError, match="override"):
        service.decide(NURSE, case_id, version=1, decision=Decision.APPROVE, reason=WHY)
    service.decide(
        NURSE, case_id, version=1, decision=Decision.APPROVE, reason=WHY,
        override_code="NEW_INFORMATION",
    )  # fmt: skip
    decision = service.get_case(case_id)["decisions"][0]
    assert decision["override_code"] == "NEW_INFORMATION"
    assert decision["recommendation"] == "PEND_MISSING_EVIDENCE"


def test_only_the_medical_director_can_deny_and_must_name_a_criterion(service: Service) -> None:
    case_id = new_case(
        service, COMPLETE[0], "Completed 2 weeks of supervised conservative therapy.", *COMPLETE[2:]
    )
    with pytest.raises(PermissionDeniedError):
        service.decide(NURSE, case_id, version=1, decision=Decision.DENY, reason=WHY)
    with pytest.raises(InvalidRequestError, match="criterion"):
        service.decide(DIRECTOR, case_id, version=1, decision=Decision.DENY, reason=WHY)
    with pytest.raises(InvalidRequestError, match="belong to this case"):
        service.decide(DIRECTOR, case_id, version=1, decision=Decision.DENY, reason=WHY,
                       criterion_ids=["NOPE"])  # fmt: skip
    service.decide(DIRECTOR, case_id, version=1, decision=Decision.DENY, reason=WHY,
                   criterion_ids=["IMG-C2"])  # fmt: skip
    letters = {c["audience"]: c["body"] for c in service.get_case(case_id)["communications"]}
    assert "IMG-2.2" in letters["provider"]
    assert "appeal" in letters["member"]


def test_a_nurse_cannot_close_an_escalated_case(service: Service) -> None:
    case_id = new_case(service, cited_policy_version=1)
    with pytest.raises(PermissionDeniedError):
        service.decide(NURSE, case_id, version=1, decision=Decision.APPROVE, reason=WHY)
    service.decide(DIRECTOR, case_id, version=1, decision=Decision.APPROVE, reason=WHY)


def test_a_case_cannot_be_decided_twice(service: Service) -> None:
    case_id = new_case(service)
    service.decide(NURSE, case_id, version=1, decision=Decision.APPROVE, reason=WHY)
    with pytest.raises(ConflictError):
        service.decide(NURSE, case_id, version=1, decision=Decision.PEND, reason=WHY)


def test_amending_creates_a_version_and_blocks_stale_decisions(service: Service) -> None:
    case_id = new_case(service, *MISSING_THERAPY)
    extra = [EvidenceItem(evidence_id="DOC-9", kind="Record", text=COMPLETE[1])]
    with pytest.raises(ConflictError):
        service.amend(PROVIDER, case_id, extra)  # Not pended yet.
    service.decide(NURSE, case_id, version=1, decision=Decision.PEND, reason=WHY)
    assert "therapy record" in service.get_case(case_id)["communications"][0]["body"].lower()
    assert service.amend(PROVIDER, case_id, extra) == 2
    service.assess(PROVIDER, case_id)
    assert service.get_case(case_id)["recommendation"] == "READY_FOR_REVIEW_APPROVE"
    with pytest.raises(ConflictError, match="version 2"):
        service.decide(NURSE, case_id, version=1, decision=Decision.APPROVE, reason=WHY)
    history = service.case_history(case_id)
    assert [h["recommendation"] for h in history] == [
        "PEND_MISSING_EVIDENCE",
        "READY_FOR_REVIEW_APPROVE",
    ]


def test_letters_are_sent_once_by_an_authorized_person(service: Service) -> None:
    case_id = new_case(service)
    service.decide(NURSE, case_id, version=1, decision=Decision.APPROVE, reason=WHY)
    letter = service.get_case(case_id)["communications"][0]["id"]
    with pytest.raises(PermissionDeniedError):
        service.approve_letter(PROVIDER, letter)
    service.approve_letter(NURSE, letter)
    with pytest.raises(ConflictError):
        service.approve_letter(NURSE, letter)
    with pytest.raises(NotFoundError):
        service.approve_letter(NURSE, 999)


def test_appeal_packet_reconstructs_the_case(service: Service) -> None:
    case_id = new_case(service)
    with pytest.raises(ConflictError):
        service.build_appeal_packet(PROVIDER, case_id)
    service.decide(NURSE, case_id, version=1, decision=Decision.APPROVE, reason=WHY)
    packet = service.build_appeal_packet(PROVIDER, case_id)
    assert packet["policy"] == "fictional-imaging v2"
    assert len(packet["criteria"]) == len(packet["documents"]) == 4
    assert service.build_appeal_packet(PROVIDER, case_id)["case_id"] == case_id


# -- Governance ------------------------------------------------------------------------


def test_publishing_policy_needs_two_people_who_did_not_write_it(service: Service) -> None:
    draft = ("fictional-therapy-visits", 3)
    with pytest.raises(PermissionDeniedError):
        service.approve_policy(STEWARD, *draft, WHY)
    service.approve_policy(AUDITOR, *draft, WHY)
    with pytest.raises(ConflictError, match="already"):
        service.approve_policy(AUDITOR, *draft, WHY)
    with pytest.raises(ConflictError, match="1 of 2"):
        service.publish_policy(STEWARD, *draft, WHY)
    service.approve_policy(DIRECTOR, *draft, WHY)
    service.publish_policy(STEWARD, *draft, WHY)
    assert service.draft_policies() == []
    with pytest.raises(ConflictError, match="cannot change"):
        service.approve_policy(DIRECTOR, *draft, WHY)


def test_no_one_can_promote_a_refused_release(service: Service) -> None:
    with pytest.raises(ConflictError, match="evaluation first"):
        service.approve_candidate(AUDITOR, "lenient-2.1", WHY)
    service.run_evaluation(LEARNER, "lenient-2.1")
    for person in (AUDITOR, DIRECTOR):
        with pytest.raises(ConflictError, match="refused"):
            service.approve_candidate(person, "lenient-2.1", WHY)
    with pytest.raises(ConflictError, match="refused"):
        service.promote(BUILDER, "lenient-2.1", WHY)


def test_promote_then_roll_back(service: Service) -> None:
    release = "broad-2.0"
    with pytest.raises(ConflictError):
        service.rollback(OPERATOR, WHY)
    service.run_evaluation(BUILDER, release)
    service.approve_candidate(AUDITOR, release, WHY)
    with pytest.raises(ConflictError, match="1 of 2"):
        service.promote(BUILDER, release, WHY)
    service.approve_candidate(DIRECTOR, release, WHY)
    service.set_stop(OPERATOR, stopped=True, reason=WHY)
    with pytest.raises(ConflictError, match="stopped"):
        service.promote(BUILDER, release, WHY)
    service.set_stop(OPERATOR, stopped=False, reason=WHY)
    service.promote(BUILDER, release, WHY)
    assert service.status()["active_candidate"] == release
    assert service.rollback(OPERATOR, WHY) == "champion-1.0"
    assert service.release_status(release) == {"decision": None, "approvals": []}


def test_emergency_stop_affects_new_cases_only(service: Service) -> None:
    before = new_case(service)
    with pytest.raises(PermissionDeniedError):
        service.set_stop(NURSE, stopped=True, reason=WHY)
    service.set_stop(OPERATOR, stopped=True, reason=WHY)
    after = new_case(service, member_id="SYN-MBR-T002")
    assert service.get_case(after)["outcome"]["reason_code"] == "EMERGENCY_STOP"
    service.decide(NURSE, before, version=1, decision=Decision.APPROVE, reason=WHY)


def test_no_role_can_both_propose_and_approve() -> None:
    p = Permission
    assert not GRANTS[p.POLICY_APPROVE] & GRANTS[p.POLICY_PUBLISH]
    assert not GRANTS[p.CANDIDATE_APPROVE] & GRANTS[p.CANDIDATE_PROMOTE]
    assert all(Role.LEARNER not in GRANTS[x] for x in (p.CASE_DECIDE, p.CASE_DENY, p.SYSTEM_STOP))


@pytest.mark.parametrize(
    "tamper",
    [
        "UPDATE audit_events SET reason = 'edited' WHERE id = 1",
        "DELETE FROM audit_events WHERE id = 1",
    ],
)
def test_editing_the_audit_log_is_detected(service: Service, tamper: str) -> None:
    new_case(service)
    assert service.store.audit_chain_is_intact()
    with service.store.engine.begin() as connection:
        connection.execute(text(tamper))
    assert not service.store.audit_chain_is_intact()


def test_reading_the_audit_log_needs_permission(service: Service) -> None:
    with pytest.raises(PermissionDeniedError):
        service.audit_events(LEARNER)


# -- Labeling --------------------------------------------------------------------------


def label(item_id: str, value: str = "PASS", note: str = "") -> dict[str, str | None]:
    return {
        "item_id": item_id, "label": value, "labeler": "Test Person", "note": note,
        "labeled_at": "2026-12-24T10:00:00+00:00",
        "failure_code": "ROUTING_UNSAFE" if value == "FAIL" else None,
    }  # fmt: skip


def test_label_edits_append_and_unsure_returns_last(service: Service) -> None:
    first = service.next_item()
    assert first is not None
    service.add_label(LEARNER, parse_labels([label(first, "UNSURE")])[0])
    assert service.next_item() != first
    assert service.calibration_report().human_labeled == 0
    for item in service.calibration.items:
        if item.item_id != first:
            service.add_label(LEARNER, parse_labels([label(item.item_id)])[0])
    assert service.next_item() == first
    with pytest.raises(InvalidRequestError, match="pass or fail"):
        service.add_label(LEARNER, parse_labels([label(first, "UNSURE")])[0])
    with pytest.raises(InvalidRequestError, match="note"):
        service.add_label(LEARNER, parse_labels([label(first)])[0])
    service.add_label(LEARNER, parse_labels([label(first, "FAIL", "Read it again.")])[0])
    assert service.label_versions(first) == 2
    assert service.next_item() is None
    assert service.calibration_report().source == "human"


def test_reset_clears_human_labels_only(service: Service) -> None:
    service.add_label(LEARNER, parse_labels([label("CAL-01")])[0])
    with pytest.raises(InvalidRequestError):
        service.reset_labels(LEARNER, "reset")
    service.reset_labels(LEARNER, "RESET")
    assert service.labels() == []
    assert len(service.calibration.seeded) == 40
    with pytest.raises(NotFoundError):
        service.add_label(LEARNER, parse_labels([label("CAL-99")])[0])


# -- Command line ----------------------------------------------------------------------


@pytest.fixture
def _in_memory(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PBA_DATABASE_URL", "sqlite://")


@pytest.mark.usefixtures("_in_memory")
def test_cli(capsys: pytest.CaptureFixture[str]) -> None:
    def output(*arguments: str, code: int = 0) -> str:
        assert cli.main(list(arguments)) == code
        return capsys.readouterr().out

    walk = output("demo")
    assert walk.startswith("Synthetic data only")
    assert "DO_NOT_PROMOTE: lenient-2.1" in walk
    assert output("eval").startswith("PROMOTE")
    assert json.loads(output("eval", "--candidate", "marginal-1.1", "--json", code=1))["checks"]
    output("eval", "--candidate", "nope", code=2)
    assert output("report").startswith("Reference labels: seeded, not human")
    assert json.loads(output("report", "--json"))["source"] == "seeded"
    assert "0/40" in output("label")
    assert "pass" in output("checks")
    assert "5.1" in output("checks", "--contrast") or "|" in output("checks", "--contrast")
    assert json.loads(output("schema", "case"))["title"] == "CaseSubmission"
    output("generate", "--check")
    output("adr-index", "--check")
