from __future__ import annotations

from collections.abc import Iterator
from dataclasses import replace
from datetime import date

import pytest
from fastapi.testclient import TestClient

from proof_before_autonomy.config import Settings
from proof_before_autonomy.corpus import Corpus
from proof_before_autonomy.domain.models import CaseSubmission, EvidenceItem
from proof_before_autonomy.evals.dataset import EvalCase, load_cases
from proof_before_autonomy.orchestrator import Candidate
from proof_before_autonomy.service import Service
from proof_before_autonomy.store import Store
from proof_before_autonomy.web.app import create_app

CHAMPION = Candidate("champion-1.0", "extract_evidence.v1", "")
COMPLETE = (
    "Qualifying diagnosis is documented by the treating clinician.",
    "Completed 8 weeks of supervised conservative therapy.",
    "The study was ordered by the treating specialist.",
    "Contraindication screening is complete.",
)


@pytest.fixture(scope="session")
def settings() -> Settings:
    # Built from the environment for paths, then pinned so a developer's own
    # variables cannot change what the tests exercise.
    return replace(
        Settings.from_env(), database_url="sqlite://", mcp_writes=False, mcp_actor="learner"
    )


@pytest.fixture(scope="session")
def corpus(settings: Settings) -> Corpus:
    return Corpus.load(settings.data_dir / "policies")


@pytest.fixture(scope="session")
def golden(settings: Settings) -> list[EvalCase]:
    return load_cases(settings.data_dir, "golden")


@pytest.fixture
def service(settings: Settings) -> Service:
    return Service(settings, Store("sqlite://"))


@pytest.fixture
def client(settings: Settings, service: Service) -> Iterator[TestClient]:
    with TestClient(create_app(settings, service), follow_redirects=False) as test_client:
        yield test_client


def submission(*sentences: str, **changes: object) -> CaseSubmission:
    """An imaging request governed by fictional-imaging v2, with one document per sentence."""
    fields: dict[str, object] = {
        "member_id": "SYN-MBR-T001",
        "member_name": "Synthetic Member",
        "provider_id": "SYN-PRV-T01",
        "provider_name": "Fictional Clinic",
        "plan_id": "SYN-PLAN-ALDERBROOK",
        "service_code": "SYN-IMG-100",
        "service_date": date(2026, 9, 10),
        "evidence": tuple(
            EvidenceItem(evidence_id=f"DOC-{i}", kind="Note", text=text)
            for i, text in enumerate(sentences or COMPLETE, start=1)
        ),
    }
    return CaseSubmission.model_validate(fields | changes)
