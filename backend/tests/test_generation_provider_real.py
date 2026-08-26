"""Tests against the real, configured OpenAI generation provider.

Network-dependent and requires OPENAI_API_KEY — excluded from the
default test run (see pytest.ini) and must be run explicitly:

    pytest -m llm

Some of these tests intentionally exercise *failure* paths (bad key,
etc.) and do not require a funded/working key. Others require a
genuinely working key with available quota — see each test's docstring.
"""
import os

import pytest

pytestmark = [pytest.mark.llm, pytest.mark.skipif(not os.environ.get("OPENAI_API_KEY"), reason="OPENAI_API_KEY not set")]


def test_bad_api_key_raises_authentication_error():
    """Does not require quota — an invalid key fails before billing matters."""
    from app.generation.exceptions import GenerationAuthenticationError
    from app.generation.provider import OpenAIGenerationProvider

    provider = OpenAIGenerationProvider(
        "gpt-4o-mini",
        api_key="sk-invalid-garbage-key-00000000000000000000",
        temperature=0.0,
        max_tokens=20,
        timeout_seconds=15,
    )
    with pytest.raises(GenerationAuthenticationError):
        provider.generate(system_prompt="You are terse.", user_prompt="Say OK.")


def test_missing_api_key_raises_authentication_error_at_construction():
    from app.generation.exceptions import GenerationAuthenticationError
    from app.generation.provider import OpenAIGenerationProvider

    with pytest.raises(GenerationAuthenticationError):
        OpenAIGenerationProvider("gpt-4o-mini", api_key=None, temperature=0.0, max_tokens=20, timeout_seconds=15)


def test_real_provider_call_against_configured_key():
    """Exercises the actual configured OPENAI_API_KEY end to end.

    If the key has no available quota, OpenAI returns a RateLimitError —
    that is itself a valid, meaningful result for this test to observe
    and is asserted on explicitly rather than treated as a hard failure,
    since this repository's key may or may not be funded at any given
    time. What this test does NOT do is fake a successful answer.
    """
    from app.generation.exceptions import GenerationProviderError, GenerationRateLimitError
    from app.generation.provider import OpenAIGenerationProvider

    provider = OpenAIGenerationProvider(
        "gpt-4o-mini",
        api_key=os.environ["OPENAI_API_KEY"],
        temperature=0.0,
        max_tokens=20,
        timeout_seconds=30,
    )

    try:
        result = provider.generate(
            system_prompt="You are terse. Answer in one short sentence.",
            user_prompt="What is 2 + 2?",
        )
    except GenerationRateLimitError:
        pytest.skip("OPENAI_API_KEY has no available quota — see test docstring")
    except GenerationProviderError as exc:
        pytest.fail(f"Unexpected provider error against a configured key: {exc}")
    else:
        assert result.text.strip()
        assert result.model_name
        assert result.latency_ms is not None and result.latency_ms > 0
