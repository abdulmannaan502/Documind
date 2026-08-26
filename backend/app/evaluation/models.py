"""Shared dataclasses for the evaluation framework."""
from dataclasses import dataclass, field


@dataclass(frozen=True)
class EvalQuery:
    """One evaluation query. `relevant_ids` is resolved at run time (real
    chunk ids after indexing a corpus) — the on-disk dataset instead
    stores stable, human-readable identifiers (expected_section /
    expected_document_name), since raw chunk UUIDs don't exist until a
    corpus is actually ingested. See dataset.py."""

    id: str
    query: str
    relevant_ids: set[str] = field(default_factory=set)
    description: str = ""


@dataclass(frozen=True)
class StageMetrics:
    """Aggregate retrieval-quality metrics for one retrieval stage
    (dense / lexical / RRF / RRF+reranked), averaged over all queries."""

    stage: str
    k: int
    num_queries: int
    recall_at_k: float
    precision_at_k: float
    mrr: float
    hit_rate_at_k: float


@dataclass(frozen=True)
class RetrievalEvaluationReport:
    stages: list[StageMetrics]

    def stage(self, name: str) -> StageMetrics | None:
        return next((s for s in self.stages if s.stage == name), None)
