"""Unit tests for citation/grounding evaluation — pure text analysis, no
network, no models."""
from app.evaluation.answer_eval import extract_citation_ids, validate_citations
from app.generation.context import ContextBuilder
from app.retrieval.result import RetrievalResult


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
        retrieval_method="hybrid_reranked",
    )


def _context(n: int):
    builder = ContextBuilder(context_k=n, max_context_chars=10_000)
    return builder.build([_result(f"c{i}", f"chunk text {i}") for i in range(n)])


class TestExtractCitationIds:
    def test_extracts_all_markers(self):
        assert extract_citation_ids("Answer with [1] and [2] and [1] again.") == {"1", "2"}

    def test_no_markers(self):
        assert extract_citation_ids("No citations here.") == set()


class TestValidateCitations:
    def test_all_citations_valid_when_used_ids_subset_of_supplied(self):
        context = _context(3)
        result = validate_citations("Employees get leave [1]. Expenses need receipts [2].", context)

        assert result.valid is True
        assert result.invalid_citation_ids == set()
        assert result.used_citation_ids == {"1", "2"}

    def test_citation_to_nonexistent_source_is_invalid(self):
        context = _context(2)  # only "1" and "2" supplied
        result = validate_citations("This claims something from [5].", context)

        assert result.valid is False
        assert result.invalid_citation_ids == {"5"}

    def test_unused_citation_ids_tracks_context_utilization(self):
        context = _context(3)  # "1", "2", "3" supplied
        result = validate_citations("Only cites the first source [1].", context)

        assert result.used_citation_ids == {"1"}
        assert result.unused_citation_ids == {"2", "3"}

    def test_has_citations_false_when_answer_cites_nothing(self):
        context = _context(2)
        result = validate_citations("I couldn't find relevant information in the available documents.", context)

        assert result.has_citations is False
        assert result.used_citation_ids == set()

    def test_citation_coverage_is_fraction_of_supplied_actually_cited(self):
        context = _context(4)
        result = validate_citations("Cites [1] and [2] only.", context)
        assert result.citation_coverage == 0.5

    def test_citation_coverage_zero_when_no_context_supplied(self):
        context = _context(0)
        result = validate_citations("No context was given.", context)
        assert result.citation_coverage == 0.0

    def test_unsupported_sentence_heuristic_flags_sentences_without_markers(self):
        context = _context(2)
        answer = "Employees get leave [1]. This sentence has no citation at all."
        result = validate_citations(answer, context)

        assert result.total_sentence_count == 2
        assert result.unsupported_sentence_count == 1

    def test_fully_cited_answer_has_zero_unsupported_sentences(self):
        context = _context(2)
        answer = "Claim one [1]. Claim two [2]."
        result = validate_citations(answer, context)
        assert result.unsupported_sentence_count == 0

    def test_empty_answer_has_no_sentences(self):
        context = _context(1)
        result = validate_citations("", context)
        assert result.total_sentence_count == 0
        assert result.unsupported_sentence_count == 0

    def test_multiple_citations_in_one_sentence_all_counted_as_supplied_usage(self):
        context = _context(3)
        result = validate_citations("Both leave and expenses are covered [1][2].", context)
        assert result.used_citation_ids == {"1", "2"}
        assert result.unsupported_sentence_count == 0
