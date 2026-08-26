"""Unit tests for RetrievalEvaluator, using contrived fake stage
functions — verifies the aggregation/comparison framework itself, no
real retrieval infra needed."""
from app.evaluation.models import EvalQuery
from app.evaluation.retrieval_eval import RetrievalEvaluator


def _perfect_stage(query: str) -> list[str]:
    # Always returns the correct chunk id first, for any query in this
    # test file's fixture set.
    mapping = {"q1": ["c1", "c2", "c3"], "q2": ["c2", "c1", "c3"]}
    return mapping[query]


def _bad_stage(query: str) -> list[str]:
    return ["cX", "cY", "cZ"]


def test_perfect_retrieval_scores_maximally():
    queries = [
        EvalQuery(id="1", query="q1", relevant_ids={"c1"}),
        EvalQuery(id="2", query="q2", relevant_ids={"c2"}),
    ]
    evaluator = RetrievalEvaluator(k=3)
    metrics = evaluator.evaluate_stage("perfect", _perfect_stage, queries)

    assert metrics.recall_at_k == 1.0
    assert metrics.mrr == 1.0
    assert metrics.hit_rate_at_k == 1.0
    assert metrics.num_queries == 2


def test_completely_wrong_retrieval_scores_zero():
    queries = [EvalQuery(id="1", query="q1", relevant_ids={"c1"})]
    evaluator = RetrievalEvaluator(k=3)
    metrics = evaluator.evaluate_stage("bad", _bad_stage, queries)

    assert metrics.recall_at_k == 0.0
    assert metrics.mrr == 0.0
    assert metrics.hit_rate_at_k == 0.0


def test_partial_retrieval_scores_between_zero_and_one():
    queries = [
        EvalQuery(id="1", query="q1", relevant_ids={"c1"}),  # perfect stage gets this right (rank 1)
        EvalQuery(id="2", query="q2", relevant_ids={"c1"}),  # perfect stage returns c2 first for q2 -> miss at rank 1, hit at rank 2
    ]
    evaluator = RetrievalEvaluator(k=3)
    metrics = evaluator.evaluate_stage("mixed", _perfect_stage, queries)

    assert 0.0 < metrics.mrr < 1.0


def test_empty_query_list_returns_zeroed_metrics_not_an_error():
    evaluator = RetrievalEvaluator(k=5)
    metrics = evaluator.evaluate_stage("empty", _perfect_stage, [])
    assert metrics.num_queries == 0
    assert metrics.recall_at_k == 0.0


def test_compare_runs_multiple_stages_and_reports_by_name():
    queries = [EvalQuery(id="1", query="q1", relevant_ids={"c1"})]
    evaluator = RetrievalEvaluator(k=3)

    report = evaluator.compare({"perfect": _perfect_stage, "bad": _bad_stage}, queries)

    assert report.stage("perfect").recall_at_k == 1.0
    assert report.stage("bad").recall_at_k == 0.0
    assert report.stage("nonexistent") is None


def test_reranking_improvement_is_visible_in_a_comparison():
    """The whole point of the framework: show whether a later stage
    (standing in for 'RRF + reranking') actually improves on an earlier
    one (standing in for 'dense only') for the same queries."""
    queries = [
        EvalQuery(id="1", query="q1", relevant_ids={"c1"}),
        EvalQuery(id="2", query="q2", relevant_ids={"c1"}),
    ]

    def _dense_only(query: str) -> list[str]:
        return ["cX", "c1", "cY"]  # relevant item buried at rank 2

    def _reranked(query: str) -> list[str]:
        return ["c1", "cX", "cY"]  # relevant item promoted to rank 1

    evaluator = RetrievalEvaluator(k=3)
    report = evaluator.compare({"dense": _dense_only, "reranked": _reranked}, queries)

    assert report.stage("reranked").mrr > report.stage("dense").mrr
