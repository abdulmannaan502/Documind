"""ContextBuilder: RetrievalResult[] -> GenerationContext.

Sits between retrieval (already fully ranked — dense + lexical + RRF +
reranking, whatever RetrievalService actually did) and prompt
construction. Never re-ranks or re-scores anything; it only selects a
budget-bounded prefix of the results it's handed and assigns stable,
sequential citation ids in that same order.
"""
from dataclasses import dataclass

from app.retrieval.result import RetrievalResult


@dataclass(frozen=True)
class ContextEntry:
    citation_id: str
    chunk_id: str
    document_id: str
    document_name: str
    page_id: str | None
    page_number: int | None
    section: str | None
    text: str
    score: float


@dataclass(frozen=True)
class GenerationContext:
    entries: list[ContextEntry]
    # True if at least one candidate within GENERATION_CONTEXT_K had to be
    # dropped because including it would have exceeded MAX_CONTEXT_CHARS.
    truncated: bool


class ContextBuilder:
    def __init__(self, *, context_k: int, max_context_chars: int) -> None:
        self.context_k = context_k
        self.max_context_chars = max_context_chars

    def build(self, results: list[RetrievalResult]) -> GenerationContext:
        candidates = results[: self.context_k]

        entries: list[ContextEntry] = []
        total_chars = 0
        truncated = False

        for i, result in enumerate(candidates, start=1):
            if total_chars + len(result.text) > self.max_context_chars:
                truncated = True
                break

            entries.append(
                ContextEntry(
                    citation_id=str(i),
                    chunk_id=result.chunk_id,
                    document_id=result.document_id,
                    document_name=result.document_name,
                    page_id=result.page_id,
                    page_number=result.page_number,
                    section=result.section,
                    text=result.text,
                    score=result.score,
                )
            )
            total_chars += len(result.text)

        return GenerationContext(entries=entries, truncated=truncated)
