"""Domain exceptions for the generation layer.

GenerationProviderError and its subtypes wrap the underlying SDK's
exceptions — callers (the /ask route) never see a raw openai.* exception.
"""


class GenerationError(Exception):
    """Base class for all generation errors."""


class GenerationDisabledError(GenerationError):
    """GENERATION_ENABLED=false — a deliberate operational choice, not a failure."""


class ContextBuildError(GenerationError):
    """Building the generation context from retrieval results failed."""


class GenerationProviderError(GenerationError):
    """Base class for provider-side (e.g. OpenAI) failures."""


class GenerationAuthenticationError(GenerationProviderError):
    """The provider rejected our credentials — a configuration problem, not a transient one."""


class GenerationRateLimitError(GenerationProviderError):
    """The provider is refusing requests right now (rate limit or quota exhaustion)."""


class GenerationTimeoutError(GenerationProviderError):
    """The provider did not respond within GENERATION_TIMEOUT_SECONDS."""


class GenerationResponseError(GenerationProviderError):
    """The provider responded, but with something unusable (empty/malformed)."""
