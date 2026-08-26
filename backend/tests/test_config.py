"""Tests for settings loading."""
import pytest
from pydantic import ValidationError

from app.core.config import Settings, get_settings


def test_settings_load_with_defaults(monkeypatch):
    # Ensure no stray env vars from the host leak into this assertion.
    monkeypatch.delenv("APP_NAME", raising=False)
    settings = Settings(_env_file=None)
    assert settings.APP_NAME == "DocuMind"
    assert settings.APP_ENV == "development"
    assert settings.API_V1_PREFIX == "/api/v1"
    assert settings.DEBUG is False


def test_settings_read_from_environment(monkeypatch):
    monkeypatch.setenv("APP_NAME", "TestApp")
    monkeypatch.setenv("DEBUG", "true")
    settings = Settings(_env_file=None)
    assert settings.APP_NAME == "TestApp"
    assert settings.DEBUG is True


def test_invalid_app_env_raises():
    with pytest.raises(ValidationError):
        Settings(_env_file=None, APP_ENV="not-a-real-environment")


def test_cors_origins_list_parses_comma_separated_values():
    settings = Settings(_env_file=None, CORS_ORIGINS="http://a.com, http://b.com")
    assert settings.cors_origins_list == ["http://a.com", "http://b.com"]


def test_get_settings_is_cached():
    assert get_settings() is get_settings()


class TestNumericRangeValidation:
    """Phase 7I: invalid numeric configuration must fail clearly at
    Settings-load time (app startup), not silently corrupt behavior
    later on the first real request."""

    @pytest.mark.parametrize(
        "field,value",
        [
            ("MAX_UPLOAD_SIZE_MB", 0),
            ("MAX_UPLOAD_SIZE_MB", -1),
            ("CHUNK_SIZE", 0),
            ("CHUNK_OVERLAP", -1),
            ("EMBEDDING_BATCH_SIZE", 0),
            ("DENSE_TOP_K", 0),
            ("LEXICAL_TOP_K", 0),
            ("MAX_SEARCH_TOP_K", 0),
            ("RRF_K", 0),
            ("RERANKER_BATCH_SIZE", 0),
            ("RERANK_CANDIDATE_K", 0),
            ("GENERATION_MAX_TOKENS", 0),
            ("GENERATION_TIMEOUT_SECONDS", 0),
            ("GENERATION_CONTEXT_K", 0),
            ("MAX_CONTEXT_CHARS", 0),
            ("MAX_CONCURRENT_EMBEDDING_REQUESTS", 0),
            ("MAX_CONCURRENT_RERANK_REQUESTS", 0),
            ("MAX_CONCURRENT_GENERATION_REQUESTS", 0),
        ],
    )
    def test_non_positive_values_rejected(self, field, value):
        with pytest.raises(ValidationError):
            Settings(_env_file=None, **{field: value})

    def test_generation_temperature_out_of_range_rejected(self):
        with pytest.raises(ValidationError):
            Settings(_env_file=None, GENERATION_TEMPERATURE=2.5)
        with pytest.raises(ValidationError):
            Settings(_env_file=None, GENERATION_TEMPERATURE=-0.1)

    def test_generation_temperature_boundary_values_accepted(self):
        assert Settings(_env_file=None, GENERATION_TEMPERATURE=0.0).GENERATION_TEMPERATURE == 0.0
        assert Settings(_env_file=None, GENERATION_TEMPERATURE=2.0).GENERATION_TEMPERATURE == 2.0

    def test_chunk_overlap_must_be_less_than_chunk_size(self):
        with pytest.raises(ValidationError):
            Settings(_env_file=None, CHUNK_SIZE=500, CHUNK_OVERLAP=500)
        with pytest.raises(ValidationError):
            Settings(_env_file=None, CHUNK_SIZE=500, CHUNK_OVERLAP=600)

    def test_chunk_overlap_zero_is_valid(self):
        settings = Settings(_env_file=None, CHUNK_SIZE=500, CHUNK_OVERLAP=0)
        assert settings.CHUNK_OVERLAP == 0

    def test_valid_configuration_loads_without_error(self):
        settings = Settings(_env_file=None, CHUNK_SIZE=1000, CHUNK_OVERLAP=150)
        assert settings.CHUNK_SIZE == 1000


class TestJwtSecretValidation:
    """Phase 8: production must refuse to start with a weak/default JWT
    secret — a forged token under a guessable key is a full auth bypass."""

    def test_default_jwt_secret_rejected_in_production(self):
        with pytest.raises(ValidationError):
            Settings(_env_file=None, APP_ENV="production")

    def test_short_jwt_secret_rejected_in_production(self):
        with pytest.raises(ValidationError):
            Settings(_env_file=None, APP_ENV="production", JWT_SECRET_KEY="too-short")

    def test_known_placeholder_values_rejected_in_production(self):
        for placeholder in ("changeme", "secret", "your-secret-key", ""):
            with pytest.raises(ValidationError):
                Settings(_env_file=None, APP_ENV="production", JWT_SECRET_KEY=placeholder)

    def test_strong_jwt_secret_accepted_in_production(self):
        settings = Settings(_env_file=None, APP_ENV="production", JWT_SECRET_KEY="x" * 32)
        assert settings.JWT_SECRET_KEY == "x" * 32

    def test_default_jwt_secret_allowed_outside_production(self):
        # Development/test/staging still get a working default so the app
        # boots without extra setup — only production enforces strength.
        settings = Settings(_env_file=None, APP_ENV="development")
        assert settings.JWT_SECRET_KEY
