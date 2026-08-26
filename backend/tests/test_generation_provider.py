"""Unit tests for the generation provider contract, using FakeGenerationProvider.

No network, no credentials — see test_generation_provider_real.py
(marked `llm`) for tests against the actual configured OpenAI provider.
"""
import pytest

from app.generation.fake import FakeGenerationProvider


def test_default_response_is_deterministic():
    provider = FakeGenerationProvider()
    first = provider.generate(system_prompt="sys", user_prompt="user")
    second = provider.generate(system_prompt="sys", user_prompt="user")
    assert first.text == second.text


def test_custom_response_text():
    provider = FakeGenerationProvider(response_text="The leave policy grants 20 days. [1]")
    result = provider.generate(system_prompt="sys", user_prompt="user")
    assert result.text == "The leave policy grants 20 days. [1]"


def test_model_name_property():
    provider = FakeGenerationProvider(model_name="my-fake-llm")
    assert provider.model_name == "my-fake-llm"
    result = provider.generate(system_prompt="sys", user_prompt="user")
    assert result.model_name == "my-fake-llm"


def test_records_calls_for_assertions():
    provider = FakeGenerationProvider()
    provider.generate(system_prompt="SYS", user_prompt="USER")
    assert provider.calls == [("SYS", "USER")]


def test_configured_exception_is_raised():
    provider = FakeGenerationProvider(exc=RuntimeError("simulated failure"))
    with pytest.raises(RuntimeError, match="simulated failure"):
        provider.generate(system_prompt="sys", user_prompt="user")


def test_does_not_fabricate_token_counts_by_default():
    provider = FakeGenerationProvider()
    result = provider.generate(system_prompt="sys", user_prompt="user")
    assert result.input_tokens is None
    assert result.output_tokens is None
    assert result.total_tokens is None
