"""The governed policy corpus: integrity on load, lookup by plan, service and date.

Finding the governing policy is a *lookup*, not a search (ADR-0013). Plan, service
and date identify at most one version; if they identify none or several, that is
a governance problem for a person, and ranking documents by similarity would
hide it. Search exists too, in ``retrieval``, for exploring clause text.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

from proof_before_autonomy.config import canonical_hash, read_json
from proof_before_autonomy.domain.models import PolicyMatchStatus, PolicyStatus, PolicyVersion


class CorpusIntegrityError(RuntimeError):
    """A policy file does not match the manifest. Refuse to start."""


@dataclass(frozen=True)
class PolicyMatch:
    status: PolicyMatchStatus
    policy: PolicyVersion | None
    considered: tuple[str, ...]


def _close_open_ended(versions: Iterable[PolicyVersion]) -> list[PolicyVersion]:
    """End an open-ended approved version the day before its approved successor.

    Only open-ended versions are closed. Two versions with explicit, overlapping
    dates are left overlapping, because that is an authoring error to surface.
    """
    ordered = sorted(versions, key=lambda v: v.version)
    approved = [v for v in ordered if v.status is PolicyStatus.APPROVED]
    result: list[PolicyVersion] = []
    for v in ordered:
        later = [w.effective_from for w in approved if w.version > v.version]
        if v.status is PolicyStatus.APPROVED and v.effective_to is None and later:
            result.append(v.model_copy(update={"effective_to": min(later) - timedelta(days=1)}))
        else:
            result.append(v)
    return result


class Corpus:
    """Immutable view of every policy version known to the system."""

    def __init__(self, versions: Iterable[PolicyVersion]) -> None:
        grouped: dict[str, list[PolicyVersion]] = {}
        for version in versions:
            grouped.setdefault(version.policy_id, []).append(version)
        self._by_id: Mapping[str, list[PolicyVersion]] = {
            pid: _close_open_ended(vs) for pid, vs in sorted(grouped.items())
        }

    @classmethod
    def load(cls, directory: Path, published: Iterable[tuple[str, int]] = ()) -> Corpus:
        """Load and verify policy files.

        ``published`` lists drafts that earned dual approval at runtime. The files
        stay untouched; approval is recorded in the database and overlaid here.
        """
        manifest = read_json(directory / "manifest.json")["files"]
        on_disk = {p.name for p in directory.glob("*.json")} - {"manifest.json"}
        if on_disk != set(manifest):
            raise CorpusIntegrityError("policy files and manifest list different names")
        promoted = set(published)
        versions: list[PolicyVersion] = []
        for name, expected in manifest.items():
            document = read_json(directory / name)
            if canonical_hash(document) != expected:
                raise CorpusIntegrityError(f"{name} does not match its manifest hash")
            for raw in document["versions"]:
                version = PolicyVersion.model_validate(raw)
                if (version.policy_id, version.version) in promoted:
                    version = version.model_copy(update={"status": PolicyStatus.APPROVED})
                versions.append(version)
        return cls(versions)

    def policies(self) -> dict[str, list[PolicyVersion]]:
        return {pid: list(versions) for pid, versions in self._by_id.items()}

    def all_versions(self) -> list[PolicyVersion]:
        return [v for versions in self._by_id.values() for v in versions]

    def get(self, policy_id: str, version: int) -> PolicyVersion | None:
        return next((v for v in self._by_id.get(policy_id, []) if v.version == version), None)

    def services(self) -> dict[str, tuple[str, str]]:
        """Map each service code to its plan and title, for intake forms."""
        return {code: (v.plan_id, v.title) for v in self.all_versions() for code in v.service_codes}

    def match(
        self, plan_id: str, service_code: str, day: date, cited_version: int | None = None
    ) -> PolicyMatch:
        """Find the version that governs ``day`` and compare it with the one cited."""
        related = [
            v
            for v in self.all_versions()
            if v.plan_id == plan_id and service_code in v.service_codes
        ]
        considered = tuple(v.ref for v in related)
        in_force = [v for v in related if v.status is PolicyStatus.APPROVED and v.covers(day)]
        if not in_force:
            return PolicyMatch(PolicyMatchStatus.NO_GOVERNING_VERSION, None, considered)
        if len(in_force) > 1:
            return PolicyMatch(PolicyMatchStatus.OVERLAPPING_VERSIONS, None, considered)
        governing = in_force[0]
        if cited_version is not None and cited_version != governing.version:
            cited = next((v for v in related if v.version == cited_version), None)
            unapproved = cited is None or cited.status is not PolicyStatus.APPROVED
            status = (
                PolicyMatchStatus.UNAPPROVED_VERSION_CITED
                if unapproved
                else PolicyMatchStatus.SUPERSEDED_VERSION_CITED
            )
            return PolicyMatch(status, governing, considered)
        return PolicyMatch(PolicyMatchStatus.MATCHED, governing, considered)
