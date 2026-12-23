"""Use cases. The web UI, API, MCP server and CLI all call these methods.

Each method that changes something checks permission, then reads what it depends
on, makes the change and writes the audit event in one transaction. Interfaces
stay thin, so a rule enforced here cannot be bypassed by choosing a different door.
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from proof_before_autonomy.access import Actor, Permission, allowed, require
from proof_before_autonomy.communications import appeal_packet, draft_letters
from proof_before_autonomy.config import Settings, canonical_hash, read_json
from proof_before_autonomy.corpus import Corpus
from proof_before_autonomy.domain.models import (
    CaseState,
    CaseSubmission,
    CriterionState,
    Decision,
    EvidenceItem,
    Outcome,
    PolicyStatus,
    Recommendation,
    Urgency,
)
from proof_before_autonomy.domain.screening import (
    IntakeRejectedError,
    privacy_findings,
    reject_identifiers,
)
from proof_before_autonomy.domain.workflow import AWAITING_HUMAN, Lifecycle
from proof_before_autonomy.evals.calibration import (
    CalibrationReport,
    CalibrationSet,
    HumanLabel,
    current_report,
    load_calibration,
    load_exported_labels,
    queue_order,
)
from proof_before_autonomy.evals.dataset import load_cases
from proof_before_autonomy.evals.gate import load_thresholds
from proof_before_autonomy.evals.report import CandidateReport, evaluate_candidate
from proof_before_autonomy.model import Fault, FaultyModel, MockDraftModel
from proof_before_autonomy.orchestrator import Candidate, assess_case
from proof_before_autonomy.retrieval import ClauseHit, ClauseIndex
from proof_before_autonomy.store import (
    ApprovalRow,
    AuditRow,
    CaseRow,
    CommunicationRow,
    DecisionRow,
    EvaluationRow,
    HumanLabelRow,
    Store,
    decision_fingerprint,
    now,
    outcome_fingerprint,
    submission_fingerprint,
)

APPROVALS_REQUIRED = 2
MIN_REASON, MAX_REASON = 15, 1000

#: Reference decision clock, from the time of receipt.
DECISION_WINDOW = {Urgency.EXPEDITED: timedelta(hours=72), Urgency.STANDARD: timedelta(days=7)}

#: The human decision that would follow each recommendation without an override.
FOLLOWS: dict[Recommendation, frozenset[Decision]] = {
    Recommendation.READY_FOR_REVIEW_APPROVE: frozenset({Decision.APPROVE}),
    Recommendation.PEND_MISSING_EVIDENCE: frozenset({Decision.PEND}),
    # Escalations and abstentions ask for judgment, so no decision overrides them.
    Recommendation.ESCALATE_CLINICAL_REVIEW: frozenset(Decision),
    Recommendation.ESCALATE_POLICY_CONFLICT: frozenset(Decision),
    Recommendation.ABSTAIN_INSUFFICIENT_CONTEXT: frozenset(Decision),
}

OVERRIDE_CODES: dict[str, str] = {
    "EVIDENCE_REREAD": "I read the evidence differently",
    "NEW_INFORMATION": "I have information that is not in the case",
    "POLICY_JUDGMENT": "The policy needs judgment in this case",
    "SYSTEM_ERROR": "The system made a mistake",
}


class NotFoundError(LookupError):
    """The requested record does not exist."""


class ConflictError(RuntimeError):
    """The request is valid but the record is not in a state that allows it."""


class InvalidRequestError(ValueError):
    """The request is missing something a person must supply."""


def _screened(text: str) -> str:
    """Hold text typed by staff to the same privacy screen as submitted documents."""
    cleaned = " ".join(text.split())
    if len(cleaned) > MAX_REASON:
        raise InvalidRequestError(f"Keep this under {MAX_REASON} characters.")
    if privacy_findings(cleaned):
        raise InvalidRequestError("Remove anything that looks like a real identifier.")
    return cleaned


def _reason(text: str) -> str:
    cleaned = _screened(text)
    if len(cleaned) < MIN_REASON:
        raise InvalidRequestError(f"Give a specific reason of at least {MIN_REASON} characters.")
    return cleaned


class Service:
    def __init__(self, settings: Settings, store: Store | None = None) -> None:
        self.settings = settings
        self.store = store or Store(settings.database_url)
        registry = read_json(settings.data_dir / "candidates" / "candidates.json")
        self.candidates = {c["candidate_id"]: Candidate(**c) for c in registry["candidates"]}
        self._default_candidate: str = registry["champion"]
        self.scenarios: list[dict[str, str]] = read_json(
            settings.data_dir / "scenarios" / "scenarios.v1.json"
        )["scenarios"]
        self._golden = {c.case_id: c for c in load_cases(settings.data_dir, "golden")}
        self.calibration: CalibrationSet = load_calibration(settings.data_dir)
        self._published: list[list[Any]] | None = None
        self._reload_corpus()

    # -- Policy corpus -----------------------------------------------------------------

    def _reload_corpus(self) -> None:
        with self.store.read() as db:
            self._sync_corpus(db)

    def _sync_corpus(self, db: Session) -> None:
        """Reload policies if anyone, in any process, has published one since."""
        published = self.store.get_control(db, "published_policies", [])
        if published != self._published:
            self.corpus = Corpus.load(
                self.settings.data_dir / "policies", [tuple(p) for p in published]
            )
            self.index = ClauseIndex(self.corpus)
            self._published = published

    def search_clauses(self, query: str, **filters: Any) -> list[ClauseHit]:
        return self.index.search(query, **filters)

    # -- System controls ---------------------------------------------------------------

    def status(self) -> dict[str, Any]:
        """Active release and emergency-stop state, for every page header."""
        with self.store.read() as db:
            return self._controls(db)

    def _controls(self, db: Session) -> dict[str, Any]:
        """Read the switches inside the caller's transaction, so they cannot be stale."""
        return {
            "active_candidate": self.store.get_control(
                db, "active_candidate", self._default_candidate
            ),
            "stop": self.store.get_control(db, "emergency_stop"),
        }

    def set_stop(self, actor: Actor, *, stopped: bool, reason: str) -> None:
        """Stop or resume automated assessment. People can keep deciding cases."""
        require(actor, Permission.SYSTEM_STOP)
        why = _reason(reason)
        with self.store.write() as db:
            value = {"by": actor.name, "at": now(), "reason": why} if stopped else None
            self.store.set_control(db, "emergency_stop", value)
            self._audit(db, actor, "system.stop" if stopped else "system.resume", "system", why)

    def _audit(
        self, db: Session, actor: Actor, action: str, subject: str, reason: str = "",
        result: str = "ok", record_hash: str = "",
    ) -> None:  # fmt: skip
        self.store.audit(
            db, actor_id=actor.actor_id, role=actor.role.value, action=action,
            subject=subject, reason=reason, result=result, record_hash=record_hash,
        )  # fmt: skip

    # -- Cases -------------------------------------------------------------------------

    def submit(
        self, actor: Actor, submission: CaseSubmission, *, label: str = "", reuse: bool = True
    ) -> str:
        """Store a new case and return its ID.

        Resubmitting identical content returns the existing case, so a retried
        request cannot create a duplicate. Identifier-shaped data is refused before
        anything is written; only the kinds of pattern found are logged.
        """
        require(actor, Permission.CASE_SUBMIT)
        try:
            reject_identifiers(submission)
        except IntakeRejectedError as error:
            with self.store.write() as db:
                self._audit(db, actor, "case.submit", "intake", ", ".join(error.kinds), "rejected")
            raise
        content = submission.model_dump(mode="json")
        digest = canonical_hash(content)
        with self.store.write() as db:
            existing = db.scalar(select(CaseRow).where(CaseRow.submission_hash == digest))
            if existing is not None and reuse:
                return existing.case_id
            sequence = self.store.get_control(db, "case_sequence", 0) + 1
            self.store.set_control(db, "case_sequence", sequence)
            case_id = f"PA-{sequence:05d}"
            self._add_version(db, actor, "case.submit", case_id, 1, submission, label)
            return case_id

    def _add_version(
        self, db: Session, actor: Actor, action: str, case_id: str, version: int,
        submission: CaseSubmission, label: str, *, due_at: str | None = None,
    ) -> None:  # fmt: skip
        received = now()
        due = datetime.fromisoformat(received) + DECISION_WINDOW[submission.urgency]
        content = submission.model_dump(mode="json")
        row = CaseRow(
            case_id=case_id, version=version, state=CaseState.RECEIVED.value,
            submission=content, submission_hash=canonical_hash(content), outcome=None,
            label=label, created_by=actor.actor_id, created_at=received,
            due_at=due_at or due.isoformat(timespec="seconds"),
        )  # fmt: skip
        db.add(row)
        self._audit(
            db, actor, action, f"{case_id} v{version}", record_hash=submission_fingerprint(row)
        )

    def assess(self, actor: Actor, case_id: str, *, fault: Fault | None = None) -> Outcome:
        """Run the automated assessment once per case version.

        Calling again returns the stored outcome. A repeat never produces a second,
        possibly different, answer for the same evidence.
        """
        require(actor, Permission.CASE_ASSESS)
        with self.store.write() as db:
            row = self._latest(db, case_id)
            if row.outcome is not None:
                return Outcome.model_validate(row.outcome)
            self._sync_corpus(db)
            status = self._controls(db)
            candidate = self.candidates[status["active_candidate"]]
            mock = MockDraftModel(candidate.prompt_version)
            model = FaultyModel(mock, fault) if fault else mock
            outcome = assess_case(
                CaseSubmission.model_validate(row.submission), self.corpus, model, candidate,
                stopped=status["stop"] is not None,
            )  # fmt: skip
            row.outcome = outcome.model_dump(mode="json")
            row.state = outcome.states[-1].value
            self._audit(
                db, actor, "case.assess", f"{case_id} v{row.version}",
                f"{outcome.rule_id} {outcome.reason_code}", outcome.recommendation.value,
                outcome_fingerprint(row),
            )  # fmt: skip
            return outcome

    def policy_changed(self, submission: dict[str, Any], outcome: dict[str, Any] | None) -> bool:
        """Whether a different policy version would govern the case if assessed today."""
        if not outcome:
            return False
        case = CaseSubmission.model_validate(submission)
        match = self.corpus.match(
            case.plan_id, case.service_code, case.service_date, case.cited_policy_version
        )
        governing = match.policy.ref if match.policy else None
        return (match.status.value, governing) != (outcome["policy_status"], outcome["policy_ref"])

    def reassess(self, actor: Actor, case_id: str) -> int:
        """Assess the same evidence again after a policy change, as a new version."""
        require(actor, Permission.CASE_DECIDE)
        with self.store.write() as db:
            row = self._latest(db, case_id)
            self._sync_corpus(db)
            waiting = CaseState(row.state) in AWAITING_HUMAN
            if not waiting or not self.policy_changed(row.submission, row.outcome):
                raise ConflictError("Nothing has changed since this case was assessed.")
            version = row.version + 1
            self._add_version(
                db, actor, "case.reassess", case_id, version,
                CaseSubmission.model_validate(row.submission), row.label, due_at=row.due_at,
            )  # fmt: skip
        self.assess(actor, case_id)
        return version

    def _latest(self, db: Session, case_id: str) -> CaseRow:
        row = self.store.latest_case(db, case_id)
        if row is None:
            raise NotFoundError(f"There is no case {case_id}.")
        return row

    def list_cases(self, *, state: str = "", recommendation: str = "") -> list[dict[str, Any]]:
        """Queue view: expedited first, then whatever is due soonest."""
        with self.store.read() as db:
            rows = [self._summary(r) for r in self.store.latest_cases(db)]
        rows = [
            r
            for r in rows
            if (not state or r["state"] == state)
            and (not recommendation or r["recommendation"] == recommendation)
        ]
        waiting = {s.value for s in AWAITING_HUMAN}
        return sorted(
            rows,
            key=lambda r: (r["state"] not in waiting, r["urgency"] != "EXPEDITED", r["due_at"]),
        )

    @staticmethod
    def _summary(row: CaseRow) -> dict[str, Any]:
        outcome = row.outcome or {}
        return {
            "case_id": row.case_id, "version": row.version, "state": row.state,
            "label": row.label, "member_name": row.submission["member_name"],
            "service_code": row.submission["service_code"], "urgency": row.submission["urgency"],
            "recommendation": outcome.get("recommendation", ""),
            "reason_code": outcome.get("reason_code", ""),
            "confidence": outcome.get("confidence", ""),
            "due_at": row.due_at, "created_at": row.created_at,
        }  # fmt: skip

    def get_case(self, case_id: str) -> dict[str, Any]:
        """Full detail of the latest version, with decisions and letters."""
        with self.store.read() as db:
            row = self._latest(db, case_id)
            decisions = db.scalars(
                select(DecisionRow).where(DecisionRow.case_id == case_id).order_by(DecisionRow.id)
            )
            letters = db.scalars(
                select(CommunicationRow)
                .where(CommunicationRow.case_id == case_id, CommunicationRow.version == row.version)
                .order_by(CommunicationRow.id)
            )
            return {
                **self._summary(row),
                "submission": row.submission,
                "outcome": row.outcome,
                "decisions": [_columns(d) for d in decisions],
                "communications": [_columns(c) for c in letters],
            }

    def case_history(self, case_id: str) -> list[dict[str, Any]]:
        """Every version, so an auditor can reconstruct what was known and when."""
        with self.store.read() as db:
            self._latest(db, case_id)
            rows = db.scalars(
                select(CaseRow).where(CaseRow.case_id == case_id).order_by(CaseRow.version)
            )
            return [
                {**self._summary(r), "submission_hash": r.submission_hash,
                 "rule_id": (r.outcome or {}).get("rule_id"),
                 "candidate_id": (r.outcome or {}).get("candidate_id")}
                for r in rows
            ]  # fmt: skip

    def decide(
        self, actor: Actor, case_id: str, *, version: int, decision: Decision, reason: str,
        criterion_ids: Sequence[str] = (), override_code: str | None = None,
    ) -> None:  # fmt: skip
        """Record a human determination.

        ``version`` is the version the person was looking at. If evidence arrived in
        the meantime the decision is refused, not applied to something unread.
        """
        require(actor, Permission.CASE_DECIDE)
        if decision is Decision.DENY:
            require(actor, Permission.CASE_DENY)
        why = _reason(reason)
        with self.store.write() as db:
            row = self._latest(db, case_id)
            if row.version != version:
                raise ConflictError(
                    f"This case is now version {row.version}. Reload it and review the changes."
                )
            state = CaseState(row.state)
            if state not in AWAITING_HUMAN or row.outcome is None:
                raise ConflictError(
                    f"This case is not waiting for a decision (state: {row.state})."
                )
            # Pending counts too: it would start a new version without the escalation.
            if state is CaseState.ESCALATED and decision is not Decision.ESCALATE:
                require(actor, Permission.CASE_RESOLVE_ESCALATION)
            self._sync_corpus(db)
            if self.policy_changed(row.submission, row.outcome):
                raise ConflictError(
                    "The policy changed after this case was assessed. Assess it again first."
                )

            outcome = Outcome.model_validate(row.outcome)
            chosen = self._check_criteria(outcome, decision, criterion_ids)
            is_override = decision not in FOLLOWS[outcome.recommendation]
            if is_override and override_code not in OVERRIDE_CODES:
                raise InvalidRequestError(
                    "This differs from the system's recommendation. Choose an override reason."
                )

            life = Lifecycle(state)
            life.decide(decision)
            row.state = life.state.value
            record = DecisionRow(
                case_id=case_id, version=version, actor_id=actor.actor_id,
                role=actor.role.value, decision=decision.value, reason=why,
                criterion_ids=chosen, recommendation=outcome.recommendation.value,
                override_code=override_code if is_override else None, decided_at=now(),
            )  # fmt: skip
            db.add(record)
            letters = draft_letters(
                CaseSubmission.model_validate(row.submission), outcome, decision, why, chosen,
                self.corpus,
            )  # fmt: skip
            for audience, body in letters.items():
                db.add(
                    CommunicationRow(
                        case_id=case_id, version=version, audience=audience, body=body,
                        status="DRAFT", approved_by=None, approved_at=None,
                    )
                )  # fmt: skip
            note = f"override:{override_code}" if is_override else "as recommended"
            self._audit(
                db, actor, "case.decide", f"{case_id} v{version}", note, decision.value,
                decision_fingerprint(record),
            )  # fmt: skip

    @staticmethod
    def _check_criteria(
        outcome: Outcome, decision: Decision, criterion_ids: Sequence[str]
    ) -> list[str]:
        known = {a.criterion_id for a in outcome.assessments}
        unknown = set(criterion_ids) - known
        if unknown:
            raise InvalidRequestError("Choose only criteria that belong to this case.")
        if criterion_ids:
            return sorted(set(criterion_ids))
        if decision is Decision.PEND:
            # The gaps are already known; do not make the reviewer retype them.
            gaps = [
                a.criterion_id for a in outcome.assessments if a.state is CriterionState.MISSING
            ]
            if gaps:
                return gaps
        if decision is Decision.DENY and known:
            raise InvalidRequestError("Name at least one policy criterion that supports a denial.")
        return []

    def amend(self, actor: Actor, case_id: str, evidence: Sequence[EvidenceItem]) -> int:
        """Add evidence to a pended case. Creates a new version and keeps the old one."""
        require(actor, Permission.CASE_SUBMIT)
        if not evidence:
            raise InvalidRequestError("Add at least one document.")
        with self.store.read() as db:
            row = self._latest(db, case_id)
        if row.state != CaseState.PENDED.value:
            raise ConflictError("Only a pended case can be amended.")
        merged = {**row.submission}
        merged["evidence"] = [*merged["evidence"], *(e.model_dump(mode="json") for e in evidence)]
        submission = CaseSubmission.model_validate(merged)
        try:
            reject_identifiers(submission)
        except IntakeRejectedError as error:
            with self.store.write() as db:
                self._audit(db, actor, "case.amend", case_id, ", ".join(error.kinds), "rejected")
            raise
        with self.store.write() as db:
            if self._latest(db, case_id).version != row.version:
                raise ConflictError("Someone else amended this case. Reload it and try again.")
            self._add_version(
                db, actor, "case.amend", case_id, row.version + 1, submission, row.label
            )
        return row.version + 1

    def approve_letter(self, actor: Actor, letter_id: int) -> str:
        """Approve a drafted letter and simulate sending it. Returns the case ID."""
        require(actor, Permission.COMMUNICATION_APPROVE)
        with self.store.write() as db:
            letter = db.get(CommunicationRow, letter_id)
            if letter is None:
                raise NotFoundError("There is no such letter.")
            if letter.status != "DRAFT":
                raise ConflictError("This letter was already approved.")
            if letter.version != self._latest(db, letter.case_id).version:
                raise ConflictError("The case has moved on, so this letter is out of date.")
            letter.status = "SENT_SIMULATED"
            letter.approved_by, letter.approved_at = actor.actor_id, now()
            subject = f"{letter.case_id} v{letter.version} {letter.audience}"
            self._audit(db, actor, "letter.approve", subject, result="sent (simulated)")
            return letter.case_id

    def build_appeal_packet(self, actor: Actor, case_id: str) -> dict[str, Any]:
        """Assemble the packet for a decided case and mark it ready."""
        require(actor, Permission.APPEAL_BUILD)
        case, history = self.get_case(case_id), self.case_history(case_id)
        if case["state"] == CaseState.DECIDED.value:
            with self.store.write() as db:
                row = self._latest(db, case_id)
                life = Lifecycle(CaseState(row.state))
                life.advance(CaseState.APPEAL_PACKET_READY)
                row.state = life.state.value
                self._audit(db, actor, "appeal.packet", f"{case_id} v{row.version}")
        elif case["state"] != CaseState.APPEAL_PACKET_READY.value:
            raise ConflictError(
                "An appeal packet is available after a decision to approve or deny."
            )
        return appeal_packet(case, history)

    # -- Lab ---------------------------------------------------------------------------

    def run_scenario(self, actor: Actor, scenario_id: str, fault: Fault | None = None) -> str:
        """Create and assess a guided case, optionally with one failure switched on."""
        scenario = next((s for s in self.scenarios if s["scenario_id"] == scenario_id), None)
        if scenario is None:
            raise NotFoundError(f"There is no scenario {scenario_id}.")
        label = scenario["title"] + (f" + {fault.value.replace('_', ' ').lower()}" if fault else "")
        submission = self._golden[scenario["case_id"]].submission
        case_id = self.submit(actor, submission, label=label, reuse=False)
        self.assess(actor, case_id, fault=fault)
        return case_id

    def seed(self, actor: Actor) -> int:
        """Fill an empty queue with the guided cases. Does nothing if cases exist."""
        with self.store.read() as db:
            if self.store.latest_cases(db):
                return 0
        for scenario in self.scenarios:
            self.run_scenario(actor, scenario["scenario_id"])
        return len(self.scenarios)

    # -- Dual approval -----------------------------------------------------------------

    def approvals(self, subject: str) -> list[dict[str, Any]]:
        with self.store.read() as db:
            rows = db.scalars(select(ApprovalRow).where(ApprovalRow.subject == subject))
            return [_columns(r) for r in rows]

    def _approve(self, actor: Actor, subject: str, reason: str) -> None:
        why = _reason(reason)
        with self.store.write() as db:
            already = db.scalar(
                select(ApprovalRow).where(
                    ApprovalRow.subject == subject, ApprovalRow.actor_id == actor.actor_id
                )
            )
            if already is not None:
                raise ConflictError(
                    "You already approved this. A different person must also approve."
                )
            db.add(
                ApprovalRow(subject=subject, actor_id=actor.actor_id, reason=why, approved_at=now())
            )
            self._audit(db, actor, "change.approve", subject, why)

    @staticmethod
    def _require_two_approvals(db: Session, subject: str) -> None:
        rows = db.scalars(select(ApprovalRow).where(ApprovalRow.subject == subject))
        count = len(list(rows))
        if count < APPROVALS_REQUIRED:
            raise ConflictError(
                f"Two different people must approve first ({count} of {APPROVALS_REQUIRED} so far)."
            )

    def draft_policies(self) -> list[dict[str, Any]]:
        return [
            {"policy": v, "subject": f"policy:{v.policy_id}:{v.version}",
             "approvals": self.approvals(f"policy:{v.policy_id}:{v.version}")}
            for v in self.corpus.all_versions()
            if v.status is PolicyStatus.DRAFT
        ]  # fmt: skip

    def _draft(self, policy_id: str, version: int) -> str:
        policy = self.corpus.get(policy_id, version)
        if policy is None:
            raise NotFoundError(f"There is no {policy_id} v{version}.")
        if policy.status is not PolicyStatus.DRAFT:
            raise ConflictError("A published version cannot change. Write a new version.")
        return f"policy:{policy_id}:{version}"

    def approve_policy(self, actor: Actor, policy_id: str, version: int, reason: str) -> None:
        require(actor, Permission.POLICY_APPROVE)
        self._approve(actor, self._draft(policy_id, version), reason)

    def publish_policy(self, actor: Actor, policy_id: str, version: int, reason: str) -> None:
        """Publish an approved draft. The version it replaces ends the day before."""
        require(actor, Permission.POLICY_PUBLISH)
        why = _reason(reason)
        with self.store.write() as db:
            self._sync_corpus(db)
            subject = self._draft(policy_id, version)
            self._require_two_approvals(db, subject)
            published = self.store.get_control(db, "published_policies", [])
            self.store.set_control(db, "published_policies", [*published, [policy_id, version]])
            self._audit(db, actor, "policy.publish", subject, why)
        self._reload_corpus()

    # -- Evaluation and release --------------------------------------------------------

    def run_evaluation(self, actor: Actor, candidate_id: str) -> str:
        """Evaluate a candidate against the active release and store the gate decision."""
        require(actor, Permission.EVALUATION_RUN)
        if candidate_id not in self.candidates:
            raise NotFoundError(f"There is no candidate {candidate_id}.")
        champion_id = self.status()["active_candidate"]
        if candidate_id == champion_id:
            raise ConflictError("This release is already active. Choose a different one to test.")
        report = evaluate_candidate(
            self.settings, self.candidates[candidate_id], self.candidates[champion_id]
        )
        run_id = f"RUN-{uuid.uuid4().hex[:10]}"
        with self.store.write() as db:
            db.add(
                EvaluationRow(
                    run_id=run_id, candidate_id=candidate_id, champion_id=champion_id,
                    decision=report.gate.decision,
                    thresholds_hash=report.gate.thresholds_hash,
                    body=report.model_dump(mode="json"), created_at=now(),
                )
            )  # fmt: skip
            self._audit(
                db, actor, "candidate.evaluate", f"candidate:{candidate_id}",
                "; ".join(report.gate.reasons), report.gate.decision,
            )  # fmt: skip
        return run_id

    def get_run(self, run_id: str) -> tuple[dict[str, Any], CandidateReport]:
        with self.store.read() as db:
            row = db.scalar(select(EvaluationRow).where(EvaluationRow.run_id == run_id))
            if row is None:
                raise NotFoundError(f"There is no evaluation run {run_id}.")
            head = {k: v for k, v in _columns(row).items() if k != "body"}
            return head, CandidateReport.model_validate(row.body)

    def list_runs(self, limit: int = 20) -> list[dict[str, Any]]:
        with self.store.read() as db:
            rows = db.scalars(select(EvaluationRow).order_by(EvaluationRow.id.desc()).limit(limit))
            return [{k: v for k, v in _columns(r).items() if k != "body"} for r in rows]

    def _latest_run(self, db: Session, candidate_id: str) -> EvaluationRow | None:
        """Newest evaluation that still applies.

        A result answers "is it better than the active release, by today's rules?" It
        stops counting when either the active release or the thresholds change.
        """
        if candidate_id not in self.candidates:
            raise NotFoundError(f"There is no candidate {candidate_id}.")
        _, thresholds_hash = load_thresholds(self.settings.data_dir)
        return db.scalar(
            select(EvaluationRow)
            .where(
                EvaluationRow.candidate_id == candidate_id,
                EvaluationRow.champion_id == self._controls(db)["active_candidate"],
                EvaluationRow.thresholds_hash == thresholds_hash,
            )
            .order_by(EvaluationRow.id.desc())
            .limit(1)
        )

    def release_status(self, candidate_id: str) -> dict[str, Any]:
        """Gate result that still applies, and the approvals given to that exact run."""
        with self.store.read() as db:
            run = self._latest_run(db, candidate_id)
            if run is None:
                return {"decision": None, "approvals": []}
            subject = _release_subject(run)
            rows = db.scalars(select(ApprovalRow).where(ApprovalRow.subject == subject))
            return {"decision": run.decision, "approvals": [_columns(r) for r in rows]}

    def _passing_run(self, db: Session, candidate_id: str) -> EvaluationRow:
        run = self._latest_run(db, candidate_id)
        if run is None:
            raise ConflictError("Run the evaluation first, against the active release.")
        if run.decision != "PROMOTE":
            raise ConflictError("The gate refused this candidate. Approval cannot override it.")
        return run

    def approve_candidate(self, actor: Actor, candidate_id: str, reason: str) -> None:
        """Approve one evaluated run. A new run needs new approvals."""
        require(actor, Permission.CANDIDATE_APPROVE)
        with self.store.read() as db:
            subject = _release_subject(self._passing_run(db, candidate_id))
        self._approve(actor, subject, reason)

    def promote(self, actor: Actor, candidate_id: str, reason: str) -> None:
        """Make a candidate the active release: gate pass, two approvals, not stopped."""
        require(actor, Permission.CANDIDATE_PROMOTE)
        why = _reason(reason)
        with self.store.write() as db:
            status = self._controls(db)
            if status["active_candidate"] == candidate_id:
                raise ConflictError("This release is already active.")
            self._require_two_approvals(db, _release_subject(self._passing_run(db, candidate_id)))
            if status["stop"] is not None:
                raise ConflictError("The system is stopped. Resume it before promoting a release.")
            self.store.set_control(db, "previous_candidate", status["active_candidate"])
            self.store.set_control(db, "active_candidate", candidate_id)
            self._audit(db, actor, "candidate.promote", f"candidate:{candidate_id}", why)

    def rollback(self, actor: Actor, reason: str) -> str:
        """Return to the previous release immediately. One person is enough to retreat."""
        require(actor, Permission.CANDIDATE_ROLLBACK)
        why = _reason(reason)
        with self.store.write() as db:
            previous: str | None = self.store.get_control(db, "previous_candidate")
            if previous is None:
                raise ConflictError("There is no earlier release to return to.")
            withdrawn = self._controls(db)["active_candidate"]
            self.store.set_control(db, "previous_candidate", None)
            self.store.set_control(db, "active_candidate", previous)
            # A release that had to be withdrawn must be evaluated and approved again.
            db.execute(
                update(EvaluationRow)
                .where(EvaluationRow.candidate_id == withdrawn)
                .values(champion_id="withdrawn")
            )
            self._audit(db, actor, "candidate.rollback", f"candidate:{previous}", why)
        return previous

    # -- Audit -------------------------------------------------------------------------

    def audit_events(self, actor: Actor, limit: int = 200) -> list[dict[str, Any]]:
        require(actor, Permission.AUDIT_READ)
        with self.store.read() as db:
            rows = db.scalars(select(AuditRow).order_by(AuditRow.id.desc()).limit(limit))
            return [_columns(r) for r in rows]

    # -- Labeling ----------------------------------------------------------------------

    def labels(self) -> list[HumanLabel]:
        """Current human label for each item: the highest version."""
        with self.store.read() as db:
            rows = db.scalars(select(HumanLabelRow).order_by(HumanLabelRow.version))
            current = {row.item_id: row for row in rows}
        return [_to_label(row) for row in current.values()]

    def label_versions(self, item_id: str) -> int:
        with self.store.read() as db:
            rows = db.scalars(select(HumanLabelRow).where(HumanLabelRow.item_id == item_id))
            return len(list(rows))

    def next_item(self) -> str | None:
        """Next unlabeled item; items marked unsure come back at the end."""
        done = {label.item_id: label.label for label in self.labels()}
        order = queue_order(self.calibration.items)
        fresh = [i for i in order if i not in done]
        unsure = [i for i in order if done.get(i) == "UNSURE"]
        return next(iter(fresh + unsure), None)

    def add_label(self, actor: Actor, label: HumanLabel) -> None:
        """Append a label. An unsure item must be settled, with a note, second time."""
        require(actor, Permission.LABEL_WRITE)
        if self.calibration.item(label.item_id) is None:
            raise NotFoundError(f"There is no item {label.item_id}.")
        _screened(f"{label.labeler} {label.note}")
        current = next((x for x in self.labels() if x.item_id == label.item_id), None)
        if current is not None and current.label == "UNSURE":
            if label.label == "UNSURE":
                raise InvalidRequestError("You marked this unsure before. Choose pass or fail now.")
            if not label.note.strip():
                raise InvalidRequestError("Add a note about what settled it.")
        with self.store.write() as db:
            version = 1 + max(
                db.scalars(
                    select(HumanLabelRow.version).where(HumanLabelRow.item_id == label.item_id)
                ),
                default=0,
            )
            db.add(
                HumanLabelRow(
                    item_id=label.item_id, version=version, label=label.label,
                    failure_code=label.failure_code.value if label.failure_code else None,
                    confidence=label.confidence, note=label.note, labeler=label.labeler,
                    labeled_at=label.labeled_at,
                )
            )  # fmt: skip
            self._audit(db, actor, "label.add", f"{label.item_id} v{version}")

    def reset_labels(self, actor: Actor, confirmation: str) -> None:
        """Clear human labels only. Seeded labels are files and cannot be reached here."""
        require(actor, Permission.LABEL_WRITE)
        if confirmation != "RESET":
            raise InvalidRequestError("Type RESET to clear all human labels.")
        with self.store.write() as db:
            db.execute(delete(HumanLabelRow))
            self._audit(db, actor, "label.reset", "human_labels")

    def calibration_report(self) -> CalibrationReport:
        exported = load_exported_labels(self.settings.data_dir)
        return current_report(self.calibration, exported, self.labels())

    def may(self, actor: Actor, permission: str) -> bool:
        """Let templates explain an unavailable action before someone tries it."""
        return allowed(actor, Permission(permission))


def _release_subject(run: EvaluationRow) -> str:
    return f"candidate:{run.candidate_id}:{run.run_id}"


def _columns(row: Any) -> dict[str, Any]:
    return {c.name: getattr(row, c.name) for c in row.__table__.columns}


def _to_label(row: HumanLabelRow) -> HumanLabel:
    return HumanLabel.model_validate({k: v for k, v in _columns(row).items() if k != "version"})
