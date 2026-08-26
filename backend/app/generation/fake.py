"""Deterministic fake GenerationProvider for tests — no network, no credentials.

Lets prompt construction, context formatting, citation handling, and
error-handling paths all be tested without ever calling a real LLM.
"""
from app.generation.base import GenerationResult


class FakeGenerationProvider:
    def __init__(
        self,
        *,
        model_name: str = "fake-generation-model",
        response_text: str | None = None,
        exc: Exception | None = None,
    ) -> None:
        self._model_name = model_name
        self._response_text = response_text
        self._exc = exc
        self.calls: list[tuple[str, str]] = []

    @property
    def model_name(self) -> str:
        return self._model_name

    def generate(self, *, system_prompt: str, user_prompt: str) -> GenerationResult:
        self.calls.append((system_prompt, user_prompt))
        if self._exc is not None:
            raise self._exc

        text = self._response_text if self._response_text is not None else "Based on the provided context. [1]"
        return GenerationResult(text=text, model_name=self._model_name, latency_ms=0.1)
