"""
Application configuration.

Centralizes all runtime configuration and reads values from environment
variables (see /.env.example at the repo root). No secrets are hardcoded
here — every value has a safe local-development default and is expected
to be overridden via the environment (or a mounted .env file) in staging
and production.
"""
from functools import lru_cache
from typing import List

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings, sourced from environment variables."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # --- General ---
    APP_NAME: str = "DocuMind"
    APP_ENV: str = "development"
    DEBUG: bool = False
    LOG_LEVEL: str = "INFO"
    API_V1_PREFIX: str = "/api/v1"

    # --- CORS ---
    # Comma-separated list of allowed origins, e.g. "http://localhost:5173,https://app.example.com"
    CORS_ORIGINS: str = "http://localhost:5173"

    # --- Datastores ---
    DATABASE_URL: str = "postgresql+psycopg2://documind:documind@postgres:5432/documind"
    REDIS_URL: str = "redis://redis:6379/0"

    # --- Qdrant ---
    QDRANT_URL: str = "http://qdrant:6333"
    QDRANT_COLLECTION: str = "documind_chunks"
    # Optional for local development; required once Qdrant auth is enabled.
    QDRANT_API_KEY: str | None = None

    # --- Document ingestion ---
    DOCUMENT_STORAGE_PATH: str = "./storage/documents"
    MAX_UPLOAD_SIZE_MB: int = Field(default=25, gt=0)
    CHUNK_SIZE: int = Field(default=1000, gt=0)
    CHUNK_OVERLAP: int = Field(default=150, ge=0)

    # --- Embeddings ---
    # Dimension is never configured here — it's read off the loaded model
    # itself (see EmbeddingProvider.dimension) so it can never drift out of
    # sync with EMBEDDING_MODEL.
    EMBEDDING_MODEL: str = "BAAI/bge-small-en-v1.5"
    EMBEDDING_DEVICE: str = "cpu"
    EMBEDDING_BATCH_SIZE: int = Field(default=32, gt=0)
    # BGE models are trained for cosine similarity, which requires
    # normalized vectors — keep this True unless EMBEDDING_MODEL changes
    # to a model with different guidance.
    EMBEDDING_NORMALIZE: bool = True

    # --- Retrieval ---
    DENSE_TOP_K: int = Field(default=20, gt=0)
    LEXICAL_TOP_K: int = Field(default=20, gt=0)
    DEFAULT_SEARCH_TOP_K: int = Field(default=10, gt=0)
    # Hard ceiling on the API's `top_k` parameter, regardless of what a
    # caller asks for — prevents e.g. top_k=100000 from turning into an
    # expensive Qdrant/Postgres scan.
    MAX_SEARCH_TOP_K: int = Field(default=100, gt=0)
    # Reciprocal Rank Fusion constant — see app/retrieval/fusion.py for
    # why RRF (rank-based) is used instead of summing raw scores.
    RRF_K: int = Field(default=60, gt=0)
    # PostgreSQL full-text search configuration name (controls stemming/
    # stopwords for to_tsquery at query time). The initial implementation
    # is optimized for English; see the search_vector migration's
    # docstring for why changing this after documents are indexed needs a
    # new migration, not just a config change.
    SEARCH_LANGUAGE: str = "english"

    # --- Reranking ---
    # See app/reranking/cross_encoder.py for why this model, and exactly
    # what its score means (not a calibrated probability).
    RERANKER_MODEL: str = "BAAI/bge-reranker-base"
    RERANKER_DEVICE: str = "cpu"
    RERANKER_BATCH_SIZE: int = Field(default=16, gt=0)
    # Hybrid candidate pool size handed to the reranker — independent of
    # DENSE_TOP_K/LEXICAL_TOP_K and of the API's requested top_k.
    RERANK_CANDIDATE_K: int = Field(default=20, gt=0)
    # Used as the API's default top_k only when reranking is enabled;
    # DEFAULT_SEARCH_TOP_K is still used when it's disabled.
    DEFAULT_RERANKED_TOP_K: int = Field(default=5, gt=0)
    # Operational on/off switch — disabling is a deliberate, visible
    # configuration choice (reranking_enabled=false in the response),
    # never a silent fallback from a failure.
    RERANKER_ENABLED: bool = True

    # --- Generation (RAG answer engine) ---
    # Cloud LLM provider — the only one this codebase has ever documented
    # (see the "Future phases" note that used to live at the bottom of
    # .env.example); the embedding/reranker models stay local/CPU-only,
    # but generation-quality output at reasonable latency on CPU-only
    # infra isn't realistic, hence a hosted provider here specifically.
    GENERATION_ENABLED: bool = True
    LLM_PROVIDER: str = "openai"
    GENERATION_MODEL: str = "gpt-4o-mini"
    # Low by default — grounded QA wants consistent, unembellished answers.
    # 0-2 matches OpenAI's own valid range for this parameter.
    GENERATION_TEMPERATURE: float = Field(default=0.0, ge=0.0, le=2.0)
    GENERATION_MAX_TOKENS: int = Field(default=1000, gt=0)
    GENERATION_TIMEOUT_SECONDS: int = Field(default=30, gt=0)
    # Never logged; read only by app.generation.provider at call time.
    OPENAI_API_KEY: str | None = None
    # Number of (reranked) chunks fed to the LLM as context — independent
    # of DENSE_TOP_K/LEXICAL_TOP_K/RERANK_CANDIDATE_K, which only govern
    # retrieval, not how much of the result set the LLM actually sees.
    GENERATION_CONTEXT_K: int = Field(default=5, gt=0)
    # Hard character budget for the assembled context block — a coarse
    # stand-in for a token budget, since not every provider exposes a
    # tokenizer; chosen to leave comfortable headroom under gpt-4o-mini's
    # context window even for GENERATION_MAX_TOKENS-sized answers.
    MAX_CONTEXT_CHARS: int = Field(default=6000, gt=0)

    # --- Resource protection (Phase 7) ---
    # In-process concurrency caps for the three genuinely expensive
    # pipeline stages — see app/core/concurrency.py. Deliberately simple
    # (a per-process semaphore, not distributed/Redis-based): a single
    # backend process is the current deployment unit, so this is enough
    # to stop a burst of concurrent requests from pegging CPU (embedding/
    # reranking) or hammering the LLM provider, without inventing
    # infrastructure this project doesn't otherwise need.
    MAX_CONCURRENT_EMBEDDING_REQUESTS: int = Field(default=4, gt=0)
    MAX_CONCURRENT_RERANK_REQUESTS: int = Field(default=2, gt=0)
    MAX_CONCURRENT_GENERATION_REQUESTS: int = Field(default=5, gt=0)

    # --- Authentication (Phase 8) ---
    # Development-only default — deliberately obvious/unsafe so that
    # forgetting to override it in a real deployment fails loudly (see
    # _validate_jwt_secret_key below) rather than silently signing tokens
    # with a guessable key.
    JWT_SECRET_KEY: str = "insecure-development-secret-change-me"
    JWT_ALGORITHM: str = "HS256"
    JWT_ACCESS_TOKEN_EXPIRE_MINUTES: int = Field(default=30, gt=0)
    MIN_PASSWORD_LENGTH: int = Field(default=8, gt=0)
    # In-process rate limits for the two unauthenticated auth endpoints —
    # same "simple per-process limiter, no Redis" philosophy as Phase 7's
    # ConcurrencyLimiter, just windowed instead of concurrency-based since
    # brute-force protection needs "N attempts per minute", not "N at once".
    AUTH_RATE_LIMIT_MAX_ATTEMPTS: int = Field(default=10, gt=0)
    AUTH_RATE_LIMIT_WINDOW_SECONDS: int = Field(default=60, gt=0)

    @property
    def max_upload_size_bytes(self) -> int:
        return self.MAX_UPLOAD_SIZE_MB * 1024 * 1024

    @field_validator("APP_ENV")
    @classmethod
    def _validate_app_env(cls, value: str) -> str:
        allowed = {"development", "staging", "production", "test"}
        if value not in allowed:
            raise ValueError(f"APP_ENV must be one of {allowed}, got {value!r}")
        return value

    _UNSAFE_JWT_SECRETS = {
        "insecure-development-secret-change-me",
        "changeme",
        "change-me",
        "secret",
        "secretkey",
        "your-secret-key",
        "",
    }

    @model_validator(mode="after")
    def _validate_jwt_secret_key(self) -> "Settings":
        # A weak/default JWT secret is a full authentication bypass, not a
        # cosmetic issue — fail startup outright in production rather than
        # letting the app silently sign tokens anyone could forge offline.
        if self.APP_ENV == "production":
            if self.JWT_SECRET_KEY.lower() in self._UNSAFE_JWT_SECRETS or len(self.JWT_SECRET_KEY) < 32:
                raise ValueError(
                    "JWT_SECRET_KEY must be a strong, unique value (32+ characters, not a default/placeholder) "
                    "when APP_ENV=production"
                )
        return self

    @model_validator(mode="after")
    def _validate_chunk_overlap_less_than_size(self) -> "Settings":
        # Mirrors RecursiveChunker's own runtime check (app/ingestion/
        # chunking/chunker.py), but at Settings-load time: a misconfigured
        # .env should fail loudly at startup, not silently on the first
        # document upload.
        if self.CHUNK_OVERLAP >= self.CHUNK_SIZE:
            raise ValueError(
                f"CHUNK_OVERLAP ({self.CHUNK_OVERLAP}) must be less than CHUNK_SIZE ({self.CHUNK_SIZE})"
            )
        return self

    @property
    def cors_origins_list(self) -> List[str]:
        return [origin.strip() for origin in self.CORS_ORIGINS.split(",") if origin.strip()]


@lru_cache
def get_settings() -> Settings:
    """Return a cached Settings instance (avoids re-parsing env on every call)."""
    return Settings()
