"""Unit tests for ContextBuilder: ranking order, citation ids, truncation."""
from app.generation.context import ContextBuilder
from app.retrieval.result import RetrievalResult


def _result(chunk_id: str, text: str, score: float = 0.5, **kwargs) -> RetrievalResult:
    return RetrievalResult(
        chunk_id=chunk_id,
        document_id=kwargs.get("document_id", "doc-1"),
        document_name=kwargs.get("document_name", "doc.txt"),
        page_id=kwargs.get("page_id"),
        page_number=kwargs.get("page_number", 1),
        section=kwargs.get("section"),
        chunk_index=kwargs.get("chunk_index", 0),
        text=text,
        score=score,
        retrieval_method="hybrid_reranked",
        rerank_score=score,
    )


def test_preserves_ranking_order():
    builder = ContextBuilder(context_k=10, max_context_chars=10_000)
    results = [_result("a", "first", score=0.9), _result("b", "second", score=0.5), _result("c", "third", score=0.1)]

    context = builder.build(results)

    assert [e.chunk_id for e in context.entries] == ["a", "b", "c"]


def test_assigns_deterministic_sequential_citation_ids():
    builder = ContextBuilder(context_k=10, max_context_chars=10_000)
    results = [_result("x", "one"), _result("y", "two"), _result("z", "three")]

    context = builder.build(results)

    assert [e.citation_id for e in context.entries] == ["1", "2", "3"]


def test_preserves_score_and_citation_metadata():
    builder = ContextBuilder(context_k=10, max_context_chars=10_000)
    result = _result("a", "text", score=0.77, document_name="Handbook", page_number=12, section="Leave Policy")

    context = builder.build([result])

    entry = context.entries[0]
    assert entry.score == 0.77
    assert entry.document_name == "Handbook"
    assert entry.page_number == 12
    assert entry.section == "Leave Policy"
    assert entry.chunk_id == "a"


def test_enforces_context_k_chunk_count_limit():
    builder = ContextBuilder(context_k=2, max_context_chars=10_000)
    results = [_result(f"c{i}", f"text {i}") for i in range(5)]

    context = builder.build(results)

    assert len(context.entries) == 2
    assert context.truncated is False  # not truncated by size — just by count, which isn't "truncation"


def test_enforces_max_context_chars_budget():
    builder = ContextBuilder(context_k=10, max_context_chars=25)
    results = [_result("a", "a" * 20), _result("b", "b" * 20), _result("c", "c" * 20)]

    context = builder.build(results)

    assert len(context.entries) == 1  # only the first fits under the 25-char budget
    assert context.truncated is True


def test_empty_results_produces_empty_context():
    builder = ContextBuilder(context_k=10, max_context_chars=10_000)
    context = builder.build([])
    assert context.entries == []
    assert context.truncated is False


def test_single_oversized_chunk_is_dropped_not_split():
    builder = ContextBuilder(context_k=10, max_context_chars=10)
    results = [_result("a", "this text is way over the character budget")]

    context = builder.build(results)

    assert context.entries == []
    assert context.truncated is True
