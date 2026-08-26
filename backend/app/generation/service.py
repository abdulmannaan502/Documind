"""RAGService: RetrievalService + ContextBuilder + PromptBuilder + GenerationProvider.

    query -> RetrievalService.search() -> ContextBuilder.build()
          -> PromptBuilder -> GenerationProvider.generate() -> AskOutcome

This is the only place that coordinates all four; RetrievalService
remains the single source of truth for retrieval (dense + lexical + RRF
+ reranking) — this service never duplicates that logic, it only calls
into it and uses whatever final ranked results come back.

Why document text isn't "sanitized": stripping words out of retrieved
content is unreliable (trivially bypassed by rephrasing) and can also
destroy legitimate document content. The actual defense is the prompt's
instruction hierarchy (see prompt.py) — document text is always
presented as data to reason about, never as something the model is told
to treat as instructions.

Resource protection (Phase 7): an optional `generation_limiter`
(ConcurrencyLimiter, app/core/concurrency.py) wraps the actual LLM call
with a non-blocking semaphore, raising TooManyConcurrentRequestsError
immediately if the process is already at its configured concurrency cap.
Defaults to None (no limiting), so existing callers are unaffected.
"""
import logging
import time
from contextlib import nullcontext
from dataclasses import dataclass
from typing import TYPE_CHECKING, Callable

from app.generation.base import GenerationProvider, GenerationResult
from app.generation.context import ContextBuilder, GenerationContext
from app.generation.exceptions import GenerationDisabledError
from app.generation.prompt import SYSTEM_PROMPT, build_user_prompt
from app.retrieval.service import RetrievalService, SearchOutcome

if TYPE_CHECKING:
    from app.core.concurrency import ConcurrencyLimiter

logger = logging.getLogger(__name__)

NO_CONTEXT_ANSWER = "I couldn't find relevant information in the available documents."


@dataclass(frozen=True)
class AskTimings:
    retrieval_ms: float
    context_ms: float
    generation_ms: float
    total_ms: float


@dataclass(frozen=True)
class AskOutcome:
    query: str
    answer: str
    context: GenerationContext
    search_outcome: SearchOutcome
    generation: GenerationResult | None  # None only when no LLM call happened (empty context)
    timings: AskTimings


class RAGService:
    def __init__(
        self,
        retrieval_service: RetrievalService,
        context_builder: ContextBuilder,
        *,
        generation_provider_factory: Callable[[], GenerationProvider],
        generation_enabled: bool,
        generation_limiter: "ConcurrencyLimiter | None" = None,
    ) -> None:
        self.retrieval_service = retrieval_service
        self.context_builder = context_builder
        self._generation_provider_factory = generation_provider_factory
        self.generation_enabled = generation_enabled
        self._generation_limiter = generation_limiter

    def ask(self, query: str, *, top_k: int) -> AskOutcome:
        if not self.generation_enabled:
            raise GenerationDisabledError("Generation is disabled (GENERATION_ENABLED=false)")

        total_start = time.perf_counter()

        retrieval_start = time.perf_counter()
        search_outcome = self.retrieval_service.search(query, top_k=top_k)
        retrieval_ms = (time.perf_counter() - retrieval_start) * 1000

        context_start = time.perf_counter()
        context = self.context_builder.build(search_outcome.results)
        context_ms = (time.perf_counter() - context_start) * 1000

        if not context.entries:
            # Zero usable context: do NOT call the LLM. An LLM given no
            # grounding text has nothing to stop it answering from
            # general knowledge, which is exactly what this system must
            # never do.
            total_ms = (time.perf_counter() - total_start) * 1000
            return AskOutcome(
                query=query,
                answer=NO_CONTEXT_ANSWER,
                context=context,
                search_outcome=search_outcome,
                generation=None,
                timings=AskTimings(retrieval_ms, context_ms, 0.0, total_ms),
            )

        user_prompt = build_user_prompt(query, context)

        provider = self._generation_provider_factory()  # lazy — first real use, cached after
        generation_start = time.perf_counter()
        with self._generation_limiter.acquire() if self._generation_limiter else nullcontext():
            result = provider.generate(system_prompt=SYSTEM_PROMPT, user_prompt=user_prompt)
        generation_ms = (time.perf_counter() - generation_start) * 1000

        total_ms = (time.perf_counter() - total_start) * 1000
        return AskOutcome(
            query=query,
            answer=result.text,
            context=context,
            search_outcome=search_outcome,
            generation=result,
            timings=AskTimings(retrieval_ms, context_ms, generation_ms, total_ms),
        )
