"""Clause search with lineage: BM25 plus character-trigram vectors.

Used to explore policy text from the UI and MCP. It never decides which policy
governs a case. Two honest limits:

* The vectors are hashed character trigrams. They tolerate typos and word forms;
  they are not semantic embeddings and do not understand synonyms.
* Similarity is computed exactly. With a few dozen clauses an approximate index
  would add a dependency and remove determinism for no gain (ADR-0013).
"""

from __future__ import annotations

import math
import re
import zlib
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from typing import Literal

from proof_before_autonomy.corpus import Corpus
from proof_before_autonomy.domain.models import PolicyClause, PolicyStatus, PolicyVersion

Mode = Literal["hybrid", "lexical", "vector"]

_DIMENSIONS = 1024
_K1, _B = 1.5, 0.75  # Standard BM25 constants.
_RRF_K = 60  # Standard reciprocal-rank-fusion constant.
_STOPWORD_TEXT = (
    "a an and any are at be been before by can did do does for from has have how in is it "
    "its many much must of on or that the their there this to was what when which who with"
)
_STOPWORDS = frozenset(_STOPWORD_TEXT.split())


@dataclass(frozen=True)
class ClauseHit:
    """A search result that always carries version, dates, owner and approval."""

    clause_id: str
    title: str
    excerpt: str
    policy_ref: str
    owner: str
    status: str
    effective_from: date
    effective_to: date | None
    score: float


def _tokens(text: str) -> list[str]:
    words = re.findall(r"[a-z0-9]+", text.lower())
    return [w.removesuffix("s") for w in words if w not in _STOPWORDS]


def _vector(text: str) -> dict[int, float]:
    """L2-normalized sparse vector of hashed character trigrams."""
    padded = f"  {' '.join(_tokens(text))}  "
    grams = (padded[i : i + 3] for i in range(len(padded) - 2))
    # crc32 is stable across processes; the built-in hash() is salted per run.
    counts = Counter(zlib.crc32(g.encode()) % _DIMENSIONS for g in grams)
    norm = math.sqrt(sum(c * c for c in counts.values())) or 1.0
    return {dim: c / norm for dim, c in counts.items()}


class ClauseIndex:
    def __init__(self, corpus: Corpus) -> None:
        self._entries: list[tuple[PolicyVersion, PolicyClause]] = [
            (version, clause) for version in corpus.all_versions() for clause in version.clauses
        ]
        texts = [f"{clause.title}. {clause.text}" for _, clause in self._entries]
        self._tokens = [Counter(_tokens(t)) for t in texts]
        self._lengths = [sum(c.values()) for c in self._tokens]
        self._mean_length = sum(self._lengths) / max(len(self._lengths), 1)
        self._vectors = [_vector(t) for t in texts]
        self._doc_freq = Counter(token for counts in self._tokens for token in counts)

    def _bm25(self, query: Sequence[str], i: int) -> float:
        n, score = len(self._entries), 0.0
        for token in query:
            tf = self._tokens[i][token]
            if tf:
                df = self._doc_freq[token]
                idf = math.log(1 + (n - df + 0.5) / (df + 0.5))
                saturation = tf + _K1 * (1 - _B + _B * self._lengths[i] / self._mean_length)
                score += idf * tf * (_K1 + 1) / saturation
        return score

    def search(
        self,
        query: str,
        *,
        on: date | None = None,
        plan_id: str | None = None,
        service_code: str | None = None,
        k: int = 5,
        mode: Mode = "hybrid",
    ) -> list[ClauseHit]:
        """Rank clauses. ``on`` restricts results to approved versions in force that day.

        Leaving ``on`` empty is allowed only so the evaluation can measure what the
        date filter is worth; every product surface passes it.
        """
        pool = [
            i
            for i, (version, _) in enumerate(self._entries)
            if (plan_id is None or version.plan_id == plan_id)
            and (service_code is None or service_code in version.service_codes)
            and (on is None or (version.status is PolicyStatus.APPROVED and version.covers(on)))
        ]
        query_tokens, query_vector = _tokens(query), _vector(query)
        lexical = {i: self._bm25(query_tokens, i) for i in pool}
        vector = {
            i: sum(w * self._vectors[i].get(dim, 0.0) for dim, w in query_vector.items())
            for i in pool
        }
        rankings = {"lexical": [lexical], "vector": [vector], "hybrid": [lexical, vector]}[mode]

        fused: Counter[int] = Counter()
        for scores in rankings:
            ordered = sorted((i for i in pool if scores[i] > 0), key=lambda i: (-scores[i], i))
            for rank, i in enumerate(ordered, start=1):
                fused[i] += 1 / (_RRF_K + rank)  # type: ignore[assignment]
        best = sorted(fused, key=lambda i: (-fused[i], i))[:k]
        return [self._hit(i, fused[i]) for i in best]

    def _hit(self, i: int, score: float) -> ClauseHit:
        version, clause = self._entries[i]
        return ClauseHit(
            clause_id=clause.clause_id,
            title=clause.title,
            excerpt=clause.text,
            policy_ref=version.ref,
            owner=version.owner,
            status=version.status.value,
            effective_from=version.effective_from,
            effective_to=version.effective_to,
            score=round(score, 5),
        )
