"""Who may do what. One permission table, checked by the service layer.

Personas are simulated and there is no sign-in. The table and the checks are the
part that would carry over to a real deployment; the identity source would not.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum


class Role(StrEnum):
    PROVIDER = "provider"
    REVIEWER = "um-reviewer"
    MEDICAL_DIRECTOR = "medical-director"
    POLICY_STEWARD = "policy-steward"
    BUILDER = "builder"
    AUDITOR = "governance-auditor"
    OPERATOR = "operator"
    LEARNER = "learner"


class Permission(StrEnum):
    CASE_SUBMIT = "case.submit"
    CASE_ASSESS = "case.assess"
    CASE_DECIDE = "case.decide"
    CASE_DENY = "case.deny"
    CASE_RESOLVE_ESCALATION = "case.resolve-escalation"
    COMMUNICATION_APPROVE = "communication.approve"
    APPEAL_BUILD = "appeal.build"
    POLICY_APPROVE = "policy.approve"
    POLICY_PUBLISH = "policy.publish"
    CANDIDATE_APPROVE = "candidate.approve"
    CANDIDATE_PROMOTE = "candidate.promote"
    CANDIDATE_ROLLBACK = "candidate.rollback"
    EVALUATION_RUN = "evaluation.run"
    SYSTEM_STOP = "system.stop"
    AUDIT_READ = "audit.read"
    LABEL_WRITE = "label.write"


_P, _R = Permission, Role

GRANTS: dict[Permission, frozenset[Role]] = {
    _P.CASE_SUBMIT: frozenset({_R.PROVIDER, _R.LEARNER}),
    _P.CASE_ASSESS: frozenset({_R.PROVIDER, _R.LEARNER, _R.REVIEWER, _R.MEDICAL_DIRECTOR}),
    _P.CASE_DECIDE: frozenset({_R.REVIEWER, _R.MEDICAL_DIRECTOR}),
    # An adverse determination, and anything the system escalated, needs a clinician.
    _P.CASE_DENY: frozenset({_R.MEDICAL_DIRECTOR}),
    _P.CASE_RESOLVE_ESCALATION: frozenset({_R.MEDICAL_DIRECTOR}),
    _P.COMMUNICATION_APPROVE: frozenset({_R.REVIEWER, _R.MEDICAL_DIRECTOR}),
    _P.APPEAL_BUILD: frozenset({_R.PROVIDER, _R.REVIEWER, _R.MEDICAL_DIRECTOR, _R.AUDITOR}),
    # The steward writes and publishes policy, so the steward cannot also approve it.
    _P.POLICY_APPROVE: frozenset({_R.MEDICAL_DIRECTOR, _R.AUDITOR}),
    _P.POLICY_PUBLISH: frozenset({_R.POLICY_STEWARD}),
    # The builder proposes and promotes, so the builder cannot also approve.
    _P.CANDIDATE_APPROVE: frozenset({_R.MEDICAL_DIRECTOR, _R.AUDITOR}),
    _P.CANDIDATE_PROMOTE: frozenset({_R.BUILDER}),
    _P.CANDIDATE_ROLLBACK: frozenset({_R.BUILDER, _R.OPERATOR}),
    _P.EVALUATION_RUN: frozenset({_R.BUILDER, _R.AUDITOR, _R.LEARNER}),
    _P.SYSTEM_STOP: frozenset({_R.OPERATOR, _R.MEDICAL_DIRECTOR}),
    _P.AUDIT_READ: frozenset({_R.AUDITOR, _R.OPERATOR, _R.MEDICAL_DIRECTOR}),
    # The builder's releases are what the judge scores, so the builder does not label.
    _P.LABEL_WRITE: frozenset({_R.LEARNER, _R.REVIEWER, _R.MEDICAL_DIRECTOR, _R.AUDITOR}),
}


@dataclass(frozen=True)
class Actor:
    actor_id: str
    name: str
    role: Role
    describes: str


ACTORS: dict[str, Actor] = {
    a.actor_id: a
    for a in (
        Actor("provider", "Provider office", _R.PROVIDER, "Submits requests and adds evidence."),
        Actor("um-reviewer", "Nurse reviewer", _R.REVIEWER, "Approves, pends or escalates."),
        Actor(
            "medical-director", "Medical director", _R.MEDICAL_DIRECTOR,
            "Resolves escalations. The only persona who may deny.",
        ),
        Actor("policy-steward", "Policy steward", _R.POLICY_STEWARD,
              "Writes and publishes policy, but cannot approve it."),
        Actor("builder", "Builder", _R.BUILDER, "Proposes, evaluates and promotes releases."),
        Actor("governance-auditor", "Governance auditor", _R.AUDITOR,
              "Approves changes and reads the audit log."),
        Actor("operator", "Operator", _R.OPERATOR, "Can stop the system and roll back."),
        Actor("learner", "Learner", _R.LEARNER, "Submits practice cases and runs evaluations."),
    )
}  # fmt: skip

#: Used when a caller does not say who they are. It cannot decide anything.
DEFAULT_ACTOR = ACTORS["learner"]


class PermissionDeniedError(PermissionError):
    def __init__(self, actor: Actor, permission: Permission) -> None:
        self.actor, self.permission = actor, permission
        self.allowed = tuple(sorted(role.value for role in GRANTS[permission]))
        super().__init__(
            f"{actor.name} may not do this ({permission.value}). "
            f"Switch to: {', '.join(self.allowed)}."
        )


def allowed(actor: Actor, permission: Permission) -> bool:
    return actor.role in GRANTS[permission]


def require(actor: Actor, permission: Permission) -> None:
    if not allowed(actor, permission):
        raise PermissionDeniedError(actor, permission)
