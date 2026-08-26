"""OpenAI-backed GenerationProvider.

The only LLM provider this codebase has ever documented (see the
"Future phases" placeholder .env.example carried since Phase 1:
LLM_PROVIDER=openai / OPENAI_API_KEY=) — used here rather than
introducing a second, competing provider choice.

Construction is cheap (no network call, no model download) — it just
validates an API key is configured, so it's safe to build eagerly. The
actual OpenAI call happens in generate(), where every failure mode is
translated into a specific GenerationProviderError subclass; nothing
from the raw openai SDK exception ever reaches the caller.
"""
import logging
import time

from app.generation.base import GenerationResult
from app.generation.exceptions import (
    GenerationAuthenticationError,
    GenerationProviderError,
    GenerationRateLimitError,
    GenerationResponseError,
    GenerationTimeoutError,
)

logger = logging.getLogger(__name__)


class OpenAIGenerationProvider:
    def __init__(
        self,
        model: str,
        *,
        api_key: str | None,
        temperature: float,
        max_tokens: int,
        timeout_seconds: int,
    ) -> None:
        if not api_key:
            # No silent "generation just doesn't work" — a missing key is
            # a configuration problem and must be an obvious, immediate
            # failure, exactly like EmbeddingModelLoadError/RerankerModelLoadError.
            raise GenerationAuthenticationError("OPENAI_API_KEY is not configured")

        # Imported here, not at module scope, so nothing that merely
        # imports this module pulls in the openai package's own imports
        # at app-startup time.
        from openai import OpenAI

        self._client = OpenAI(api_key=api_key, timeout=timeout_seconds)
        self._model = model
        self._temperature = temperature
        self._max_tokens = max_tokens
        logger.info("Configured OpenAI generation provider (model=%s)", model)

    @property
    def model_name(self) -> str:
        return self._model

    def generate(self, *, system_prompt: str, user_prompt: str) -> GenerationResult:
        import openai

        start = time.perf_counter()
        try:
            response = self._client.chat.completions.create(
                model=self._model,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                temperature=self._temperature,
                max_tokens=self._max_tokens,
            )
        except openai.AuthenticationError as exc:
            raise GenerationAuthenticationError(f"OpenAI rejected the configured API key: {exc}") from exc
        except openai.RateLimitError as exc:
            raise GenerationRateLimitError(f"OpenAI is rate-limiting or out of quota: {exc}") from exc
        except openai.APITimeoutError as exc:
            raise GenerationTimeoutError(f"OpenAI request timed out: {exc}") from exc
        except openai.APIError as exc:
            # Catch-all for every other SDK error (connection failure, bad
            # request, 5xx from OpenAI, ...) — still never a raw leak,
            # always translated to our own exception type.
            raise GenerationProviderError(f"OpenAI request failed: {type(exc).__name__}: {exc}") from exc
        latency_ms = (time.perf_counter() - start) * 1000

        if not response.choices:
            raise GenerationResponseError("OpenAI response contained no choices")

        text = response.choices[0].message.content
        if not text or not text.strip():
            raise GenerationResponseError("OpenAI response had empty content")

        usage = response.usage
        return GenerationResult(
            text=text,
            model_name=response.model or self._model,
            input_tokens=usage.prompt_tokens if usage else None,
            output_tokens=usage.completion_tokens if usage else None,
            total_tokens=usage.total_tokens if usage else None,
            latency_ms=latency_ms,
        )
