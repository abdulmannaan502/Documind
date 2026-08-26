"""Generation provider interface.

Deliberately narrow: one method, one identity property, and a plain
result. A provider receives an already-built system/user prompt pair —
it never sees retrieval results, chunk metadata, or a database — and
returns generated text plus whatever usage/timing data it can actually
report. Token counts are left null rather than estimated when a
provider doesn't expose them.
"""
from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class GenerationResult:
    text: str
    model_name: str
    input_tokens: int | None = None
    output_tokens: int | None = None
    total_tokens: int | None = None
    latency_ms: float | None = None


class GenerationProvider(Protocol):
    @property
    def model_name(self) -> str:
        """Identifier for the generation model in use."""

    def generate(self, *, system_prompt: str, user_prompt: str) -> GenerationResult:
        """Generate text from a system/user prompt pair.

        Raises a GenerationProviderError subclass (see exceptions.py) on
        any failure — never leaks a raw SDK exception to the caller.
        """
