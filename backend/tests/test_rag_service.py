"""Unit tests for RAGService: retrieval -> context -> prompt -> generation
orchestration. Uses stub retrievers + FakeGenerationProvider — no real
Postgres, Qdrant, embedding model, reranker, or LLM."""
import pytest

from app.generation.context import ContextBuilder
from app.generation.exceptions import GenerationDisabledError, GenerationProviderError
from app.generation.fake import FakeGenerationProvider
from app.generation.service import NO_CONTEXT_ANSWER, RAGService
from app.retrieval.fusion import RRFFusion
from app.retrieval.result import RetrievalResult
from app.retrieval.service import RetrievalService


def _result(chunk_id: str, text: str, score: float = 0.5, method: str = "dense") -> RetrievalResult:
    return RetrievalResult(
        chunk_id=chunk_id,
        document_id="doc-1",
        document_name="doc.txt",
        page_id=None,
        page_number=1,
        section=None,
        chunk_index=0,
        text=text,
        score=score,
        retrieval_method=method,
    )


class _StubRetriever:
    def __init__(self, results=None):
        self._results = results or []
        self.call_count = 0

    def retrieve(self, query, top_k=None):
        self.call_count += 1
        return self._results


class _CountingGenerationFactory:
    def __init__(self, provider=None):
        self.provider = provider or FakeGenerationProvider()
        self.call_count = 0

    def __call__(self):
        self.call_count += 1
        return self.provider


def _rag_service(
    dense_results,
    lexical_results=None,
    *,
    generation_factory=None,
    generation_enabled=True,
    context_k=5,
    max_context_chars=6000,
):
    dense = _StubRetriever(dense_results)
    lexical = _StubRetriever(lexical_results or [])
    retrieval_service = RetrievalService(
        dense, lexical, RRFFusion(k=60), reranker_factory=None, reranking_enabled=False, rerank_candidate_k=20
    )
    context_builder = ContextBuilder(context_k=context_k, max_context_chars=max_context_chars)
    generation_factory = generation_factory or _CountingGenerationFactory()
    service = RAGService(
        retrieval_service,
        context_builder,
        generation_provider_factory=generation_factory,
        generation_enabled=generation_enabled,
    )
    return service, generation_factory


def test_retrieval_results_flow_into_citations():
    dense = [_result("a", "Leave policy text", score=0.9), _result("b", "Expense policy text", score=0.7)]
    service, _ = _rag_service(dense)

    outcome = service.ask("leave policy", top_k=5)

    citation_ids = {c.chunk_id for c in outcome.context.entries}
    assert citation_ids == {"a", "b"}


def test_citations_correspond_exactly_to_supplied_chunks():
    dense = [_result("a", "Leave policy text", score=0.9)]
    service, factory = _rag_service(dense)

    outcome = service.ask("leave policy", top_k=5)

    system_prompt, user_prompt = factory.provider.calls[0]
    assert "Leave policy text" in user_prompt
    assert len(outcome.context.entries) == 1
    assert outcome.context.entries[0].chunk_id == "a"


def test_no_llm_call_when_zero_retrieval_results():
    service, factory = _rag_service(dense_results=[])

    outcome = service.ask("nothing matches", top_k=5)

    assert factory.call_count == 0
    assert outcome.answer == NO_CONTEXT_ANSWER
    assert outcome.context.entries == []
    assert outcome.generation is None


def test_generation_failure_propagates_as_structured_error():
    failing_provider = FakeGenerationProvider(exc=GenerationProviderError("simulated upstream failure"))
    factory = _CountingGenerationFactory(failing_provider)
    dense = [_result("a", "some text")]
    service, _ = _rag_service(dense, generation_factory=factory)

    with pytest.raises(GenerationProviderError):
        service.ask("query", top_k=5)


def test_generation_disabled_raises_before_any_retrieval_or_generation():
    dense = [_result("a", "some text")]
    dense_retriever_calls = []

    class _TrackedRetriever(_StubRetriever):
        def retrieve(self, query, top_k=None):
            dense_retriever_calls.append(query)
            return super().retrieve(query, top_k)

    lexical = _StubRetriever([])
    retrieval_service = RetrievalService(
        _TrackedRetriever(dense), lexical, RRFFusion(k=60), reranker_factory=None, reranking_enabled=False, rerank_candidate_k=20
    )
    context_builder = ContextBuilder(context_k=5, max_context_chars=6000)
    factory = _CountingGenerationFactory()
    service = RAGService(
        retrieval_service, context_builder, generation_provider_factory=factory, generation_enabled=False
    )

    with pytest.raises(GenerationDisabledError):
        service.ask("query", top_k=5)

    assert dense_retriever_calls == []  # short-circuited before retrieval even runs
    assert factory.call_count == 0


def test_metadata_is_preserved_end_to_end():
    dense = [_result("a", "some text", score=0.9)]
    service, factory = _rag_service(dense)

    outcome = service.ask("query", top_k=5)

    assert outcome.search_outcome.dense_candidates == 1
    assert outcome.generation is not None
    assert outcome.generation.model_name == factory.provider.model_name
    assert outcome.timings.retrieval_ms >= 0
    assert outcome.timings.context_ms >= 0
    assert outcome.timings.generation_ms >= 0
    assert outcome.timings.total_ms >= outcome.timings.retrieval_ms


def test_context_k_limits_how_many_results_are_used_for_context():
    dense = [_result(f"c{i}", f"text {i}", score=1.0 - i * 0.01) for i in range(10)]
    service, _ = _rag_service(dense, context_k=3)

    outcome = service.ask("query", top_k=10)

    assert len(outcome.context.entries) == 3
