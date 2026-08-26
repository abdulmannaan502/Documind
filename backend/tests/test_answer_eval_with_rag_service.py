"""Ties citation evaluation into a full RAGService.ask() flow, using
FakeGenerationProvider — demonstrates and tests the intended usage
(evaluate an AskOutcome's answer against its own context) without any
real infra or LLM credentials."""
from app.evaluation.answer_eval import validate_citations
from app.generation.context import ContextBuilder
from app.generation.fake import FakeGenerationProvider
from app.generation.service import RAGService
from app.retrieval.fusion import RRFFusion
from app.retrieval.result import RetrievalResult
from app.retrieval.service import RetrievalService


def _result(chunk_id: str, text: str) -> RetrievalResult:
    return RetrievalResult(
        chunk_id=chunk_id,
        document_id="doc-1",
        document_name="handbook.md",
        page_id=None,
        page_number=1,
        section="Leave Policy",
        chunk_index=0,
        text=text,
        score=0.9,
        retrieval_method="dense",
    )


class _StubRetriever:
    def __init__(self, results):
        self._results = results

    def retrieve(self, query, top_k=None):
        return self._results


def _rag_service(dense_results, generation_provider):
    retrieval_service = RetrievalService(
        _StubRetriever(dense_results), _StubRetriever([]), RRFFusion(k=60),
        reranker_factory=None, reranking_enabled=False, rerank_candidate_k=20,
    )
    context_builder = ContextBuilder(context_k=5, max_context_chars=6000)
    return RAGService(
        retrieval_service, context_builder,
        generation_provider_factory=lambda: generation_provider, generation_enabled=True,
    )


def test_well_formed_answer_passes_citation_validation():
    dense = [_result("a", "Employees get 20 days leave."), _result("b", "Unused leave carries over.")]
    provider = FakeGenerationProvider(response_text="Employees get 20 days of leave [1], which can carry over [2].")
    service = _rag_service(dense, provider)

    outcome = service.ask("leave policy", top_k=5)
    result = validate_citations(outcome.answer, outcome.context)

    assert result.valid is True
    assert result.used_citation_ids == {"1", "2"}
    assert result.unused_citation_ids == set()
    assert result.citation_coverage == 1.0


def test_answer_citing_a_nonexistent_source_is_flagged_invalid():
    dense = [_result("a", "Employees get 20 days leave.")]
    # A misbehaving/hallucinating provider citing [9], which was never supplied.
    provider = FakeGenerationProvider(response_text="Something [9].")
    service = _rag_service(dense, provider)

    outcome = service.ask("leave policy", top_k=5)
    result = validate_citations(outcome.answer, outcome.context)

    assert result.valid is False
    assert result.invalid_citation_ids == {"9"}


def test_no_context_answer_has_no_citations_and_is_not_flagged_invalid():
    provider = FakeGenerationProvider()  # never called — no results
    service = _rag_service([], provider)

    outcome = service.ask("nothing matches", top_k=5)
    result = validate_citations(outcome.answer, outcome.context)

    assert result.valid is True  # vacuously — no citations used, none invalid
    assert result.has_citations is False
    assert result.supplied_citation_ids == set()


def test_partially_cited_answer_shows_unused_context_entries():
    dense = [_result("a", "text a"), _result("b", "text b"), _result("c", "text c")]
    provider = FakeGenerationProvider(response_text="Only discusses the first point [1].")
    service = _rag_service(dense, provider)

    outcome = service.ask("query", top_k=5)
    result = validate_citations(outcome.answer, outcome.context)

    assert result.used_citation_ids == {"1"}
    assert result.unused_citation_ids == {"2", "3"}
    assert result.citation_coverage == 1 / 3
