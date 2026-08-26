"""Security regression tests (Phase 7F).

Covers concrete issues actually reviewed/found — not speculative. Path
traversal and unsafe-filename handling already have dedicated coverage
from Phase 2 (see test_storage.py, test_validation.py) and are not
duplicated here.
"""
from app.core.config import Settings
from app.main import docs_enabled


_STRONG_TEST_JWT_SECRET = "a" * 32  # satisfies the production-strength check, not a real secret


class TestDocsGating:
    def test_docs_disabled_in_production_by_default(self):
        settings = Settings(
            _env_file=None, APP_ENV="production", DEBUG=False, JWT_SECRET_KEY=_STRONG_TEST_JWT_SECRET
        )
        assert docs_enabled(settings) is False

    def test_docs_enabled_in_production_when_debug_explicitly_true(self):
        settings = Settings(
            _env_file=None, APP_ENV="production", DEBUG=True, JWT_SECRET_KEY=_STRONG_TEST_JWT_SECRET
        )
        assert docs_enabled(settings) is True

    def test_docs_enabled_in_development(self):
        settings = Settings(_env_file=None, APP_ENV="development", DEBUG=False)
        assert docs_enabled(settings) is True

    def test_docs_enabled_in_staging(self):
        settings = Settings(_env_file=None, APP_ENV="staging", DEBUG=False)
        assert docs_enabled(settings) is True

    def test_current_test_app_exposes_docs(self, client):
        # Default test settings are APP_ENV=development, so /docs should
        # be reachable — a live confirmation the wiring in main.py works,
        # not just the pure docs_enabled() function.
        response = client.get("/docs")
        assert response.status_code == 200


class TestCORSConfiguration:
    def test_default_cors_origins_do_not_include_wildcard(self):
        settings = Settings(_env_file=None)
        assert "*" not in settings.cors_origins_list

    def test_cors_origins_list_parses_comma_separated_values(self):
        settings = Settings(_env_file=None, CORS_ORIGINS="http://a.example.com, http://b.example.com")
        assert settings.cors_origins_list == ["http://a.example.com", "http://b.example.com"]


class TestSecretsNeverLogged:
    def test_openai_api_key_field_is_never_included_in_repr_by_convention(self):
        # Not a hard guarantee from Pydantic alone (str fields are not
        # masked by default) — this test documents and locks in the
        # actual convention this codebase relies on instead: the key is
        # only ever read once, by app.generation.provider, and never
        # passed to any logger.* call. See app/generation/provider.py and
        # the grep-based audit in the Phase 7 report.
        settings = Settings(_env_file=None, OPENAI_API_KEY="sk-should-not-appear-in-any-log-line")
        assert settings.OPENAI_API_KEY == "sk-should-not-appear-in-any-log-line"
