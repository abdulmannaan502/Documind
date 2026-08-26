"""Shared FastAPI dependencies for the API layer."""
import uuid

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.concurrency import get_embedding_limiter, get_generation_limiter, get_rerank_limiter
from app.core.config import Settings, get_settings
from app.core.errors import APIError
from app.core.security import TokenExpiredError, TokenInvalidError, decode_access_token
from app.db.database import get_db
from app.embedding.base import EmbeddingProvider
from app.embedding.factory import get_embedding_provider
from app.generation.context import ContextBuilder
from app.generation.factory import get_generation_provider
from app.generation.service import RAGService
from app.indexing.service import IndexingService
from app.ingestion.service import IngestionService
from app.models.user import User
from app.reranking.factory import get_reranker
from app.retrieval.dense import DenseRetriever
from app.retrieval.fusion import RRFFusion
from app.retrieval.lexical import LexicalRetriever
from app.retrieval.service import RetrievalService
from app.services.storage.base import DocumentStorage
from app.services.storage.factory import get_storage
from app.services.vectorstore.base import VectorStore
from app.services.vectorstore.factory import get_vector_store

# auto_error=False so a missing Authorization header produces our own
# structured MISSING_TOKEN error (via get_current_user) instead of
# FastAPI's default plain-text 403.
_bearer_scheme = HTTPBearer(auto_error=False)


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> User:
    if credentials is None or not credentials.credentials:
        raise APIError(401, "MISSING_TOKEN", "Authentication required")

    try:
        user_id = decode_access_token(credentials.credentials, settings=settings)
    except TokenExpiredError as exc:
        raise APIError(401, "TOKEN_EXPIRED", "Access token has expired") from exc
    except TokenInvalidError as exc:
        raise APIError(401, "TOKEN_INVALID", "Access token is invalid") from exc

    user = db.query(User).filter(User.id == user_id).first()
    if user is None:
        raise APIError(401, "TOKEN_INVALID", "Access token is invalid")
    return user


def get_current_active_user(current_user: User = Depends(get_current_user)) -> User:
    if not current_user.is_active:
        raise APIError(401, "INACTIVE_USER", "User account is inactive")
    return current_user


def _client_key(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def _build_retrieval_service(
    db: Session,
    embedding_provider: EmbeddingProvider,
    vector_store: VectorStore,
    settings: Settings,
    owner_id: uuid.UUID,
) -> RetrievalService:
    dense = DenseRetriever(db, embedding_provider, vector_store, top_k=settings.DENSE_TOP_K, owner_id=owner_id)
    lexical = LexicalRetriever(db, language=settings.SEARCH_LANGUAGE, top_k=settings.LEXICAL_TOP_K, owner_id=owner_id)
    fusion = RRFFusion(k=settings.RRF_K)
    return RetrievalService(
        dense,
        lexical,
        fusion,
        # A function reference, not a resolved instance — RetrievalService
        # only calls this (triggering the lazy model load) once it has
        # already decided reranking should actually happen this request.
        reranker_factory=get_reranker,
        reranking_enabled=settings.RERANKER_ENABLED,
        rerank_candidate_k=settings.RERANK_CANDIDATE_K,
        embedding_limiter=get_embedding_limiter(),
        rerank_limiter=get_rerank_limiter(),
    )


def get_ingestion_service(
    db: Session = Depends(get_db),
    storage: DocumentStorage = Depends(get_storage),
    current_user: User = Depends(get_current_active_user),
) -> IngestionService:
    return IngestionService(db, storage)


def get_indexing_service(
    db: Session = Depends(get_db),
    embedding_provider: EmbeddingProvider = Depends(get_embedding_provider),
    vector_store: VectorStore = Depends(get_vector_store),
    current_user: User = Depends(get_current_active_user),
) -> IndexingService:
    return IndexingService(db, embedding_provider, vector_store)


def get_retrieval_service(
    db: Session = Depends(get_db),
    embedding_provider: EmbeddingProvider = Depends(get_embedding_provider),
    vector_store: VectorStore = Depends(get_vector_store),
    current_user: User = Depends(get_current_active_user),
) -> RetrievalService:
    return _build_retrieval_service(db, embedding_provider, vector_store, get_settings(), current_user.id)


def get_rag_service(
    db: Session = Depends(get_db),
    embedding_provider: EmbeddingProvider = Depends(get_embedding_provider),
    vector_store: VectorStore = Depends(get_vector_store),
    current_user: User = Depends(get_current_active_user),
) -> RAGService:
    settings = get_settings()
    retrieval_service = _build_retrieval_service(db, embedding_provider, vector_store, settings, current_user.id)
    context_builder = ContextBuilder(context_k=settings.GENERATION_CONTEXT_K, max_context_chars=settings.MAX_CONTEXT_CHARS)
    return RAGService(
        retrieval_service,
        context_builder,
        # Same lazy-factory pattern as reranker_factory above — never
        # constructs/validates the OpenAI client until RAGService has
        # already decided an LLM call is actually going to happen.
        generation_provider_factory=get_generation_provider,
        generation_enabled=settings.GENERATION_ENABLED,
        generation_limiter=get_generation_limiter(),
    )
