"""RetrievalEvaluator: runs a set of EvalQuery through any retrieval
callable and aggregates Recall@K / Precision@K / MRR / Hit Rate@K.

Deliberately decoupled from RetrievalService/DenseRetriever/etc: it only
needs a callable `query -> list[chunk_id]` per stage, so it works
identically against fakes (default test tier) or real dense/lexical/RRF/
reranked retrieval (integration+model tier) — see tests/test_retrieval_evaluator.py
and tests/integration/test_retrieval_evaluation_integration.py respectively.
"""
from typing import Callable

from app.evaluation.metrics import hit_rate_at_k, mean, precision_at_k, recall_at_k, reciprocal_rank
from app.evaluation.models import EvalQuery, RetrievalEvaluationReport, StageMetrics

# A stage function receives a query string and returns retrieved ids,
# best match first — nothing more specific than that, so it can wrap a
# DenseRetriever, a LexicalRetriever, or a full RetrievalService.
StageFn = Callable[[str], list[str]]


class RetrievalEvaluator:
    def __init__(self, k: int = 5) -> None:
        self.k = k

    def evaluate_stage(self, stage: str, stage_fn: StageFn, queries: list[EvalQuery]) -> StageMetrics:
        if not queries:
            return StageMetrics(stage=stage, k=self.k, num_queries=0, recall_at_k=0.0, precision_at_k=0.0, mrr=0.0, hit_rate_at_k=0.0)

        recalls, precisions, rrs, hits = [], [], [], []
        for eval_query in queries:
            retrieved_ids = stage_fn(eval_query.query)
            recalls.append(recall_at_k(retrieved_ids, eval_query.relevant_ids, self.k))
            precisions.append(precision_at_k(retrieved_ids, eval_query.relevant_ids, self.k))
            rrs.append(reciprocal_rank(retrieved_ids, eval_query.relevant_ids))
            hits.append(hit_rate_at_k(retrieved_ids, eval_query.relevant_ids, self.k))

        return StageMetrics(
            stage=stage,
            k=self.k,
            num_queries=len(queries),
            recall_at_k=mean(recalls),
            precision_at_k=mean(precisions),
            mrr=mean(rrs),
            hit_rate_at_k=mean(hits),
        )

    def compare(self, stages: dict[str, StageFn], queries: list[EvalQuery]) -> RetrievalEvaluationReport:
        return RetrievalEvaluationReport(
            stages=[self.evaluate_stage(name, fn, queries) for name, fn in stages.items()]
        )
