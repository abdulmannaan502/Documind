"""Real retrieval-quality evaluation: dense vs lexical vs RRF vs RRF+reranked.

Uploads/ingests/indexes the evaluation corpus fixture through the real
pipeline (real PostgreSQL, real Qdrant, the real embedding model, the
real cross-encoder reranker), resolves evaluation/datasets/retrieval_eval.json
against the resulting chunk ids, and runs RetrievalEvaluator across all
four stages — this is what actually produces the measured numbers
reported in the Phase 7 report (never hand-typed).

Skipped unless PostgreSQL and Qdrant are reachable; also downloads/loads
the real embedding + reranker models (marked `model`).
"""
import io
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings
from app.db.base_models import Base
from app.db.database import engine
from app.evaluation.dataset import IndexedChunk, load_raw_dataset, resolve_relevant_ids
from app.evaluation.retrieval_eval import RetrievalEvaluator
from app.embedding.factory import get_embedding_provider
from app.main import app
from app.models.document import Document, DocumentChunk
from app.reranking.factory import get_reranker
from app.retrieval.dense import DenseRetriever
from app.retrieval.fusion import RRFFusion
from app.retrieval.lexical import LexicalRetriever
from app.retrieval.service import RetrievalService
from app.services.storage.factory import get_storage
from app.services.storage.local import LocalDocumentStorage
from app.services.vectorstore.exceptions import VectorStoreUnavailableError
from app.services.vectorstore.factory import get_vector_store
from app.services.vectorstore.qdrant import QdrantVectorStore
from tests.conftest import FIXTURES_DIR


def _database_reachable() -> bool:
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return True
    except SQLAlchemyError:
        return False


def _qdrant_reachable() -> bool:
    try:
        QdrantVectorStore(get_settings().QDRANT_URL, "documind_connectivity_check").count()
        return True
    except VectorStoreUnavailableError:
        return False


pytestmark = [
    pytest.mark.integration,
    pytest.mark.model,
    pytest.mark.skipif(not _database_reachable(), reason="PostgreSQL is not reachable at DATABASE_URL"),
    pytest.mark.skipif(not _qdrant_reachable(), reason="Qdrant is not reachable at QDRANT_URL"),
]


@pytest.fixture
def eval_client(tmp_path, authed_as):
    Base.metadata.create_all(bind=engine)

    collection_name = f"documind_eval_{uuid.uuid4().hex[:8]}"
    test_store = QdrantVectorStore(get_settings().QDRANT_URL, collection_name)
    storage = LocalDocumentStorage(tmp_path / "documents")

    app.dependency_overrides[get_storage] = lambda: storage
    app.dependency_overrides[get_vector_store] = lambda: test_store
    client = TestClient(app)

    yield client

    app.dependency_overrides.pop(get_storage, None)
    app.dependency_overrides.pop(get_vector_store, None)
    test_store.delete_collection()


def test_compare_dense_lexical_rrf_and_reranked_retrieval(eval_client, authed_as, capsys):
    settings = get_settings()
    owner_id = authed_as().id

    content = (FIXTURES_DIR / "eval_corpus.md").read_bytes()
    upload_response = eval_client.post(
        "/api/v1/documents", files={"file": ("eval_corpus.md", io.BytesIO(content), "text/markdown")}
    )
    assert upload_response.status_code == 201
    document_id = upload_response.json()["id"]

    index_response = eval_client.post(f"/api/v1/documents/{document_id}/index")
    assert index_response.status_code == 200
    assert index_response.json()["failed_chunks"] == 0

    db_engine = engine
    session: Session = sessionmaker(bind=db_engine)()
    try:
        document = session.query(Document).filter(Document.id == document_id).one()
        chunks = session.query(DocumentChunk).filter(DocumentChunk.document_id == document.id).all()
        indexed_chunks = [
            IndexedChunk(
                chunk_id=str(c.id),
                section=c.chunk_metadata.get("section"),
                document_name=document.original_filename,
            )
            for c in chunks
        ]

        raw_queries = load_raw_dataset()
        eval_queries = resolve_relevant_ids(raw_queries, indexed_chunks)
        assert all(q.relevant_ids for q in eval_queries), "every eval query must resolve to >=1 real chunk id"

        embedding_provider = get_embedding_provider()
        vector_store = app.dependency_overrides[get_vector_store]()

        dense_retriever = DenseRetriever(
            session, embedding_provider, vector_store, top_k=settings.DENSE_TOP_K, owner_id=owner_id
        )
        lexical_retriever = LexicalRetriever(
            session, language=settings.SEARCH_LANGUAGE, top_k=settings.LEXICAL_TOP_K, owner_id=owner_id
        )

        rrf_service = RetrievalService(
            dense_retriever, lexical_retriever, RRFFusion(k=settings.RRF_K),
            reranker_factory=None, reranking_enabled=False, rerank_candidate_k=settings.RERANK_CANDIDATE_K,
        )
        reranked_service = RetrievalService(
            dense_retriever, lexical_retriever, RRFFusion(k=settings.RRF_K),
            reranker_factory=get_reranker, reranking_enabled=True, rerank_candidate_k=settings.RERANK_CANDIDATE_K,
        )

        K = 5
        evaluator = RetrievalEvaluator(k=K)
        report = evaluator.compare(
            {
                "dense": lambda q: [r.chunk_id for r in dense_retriever.retrieve(q, top_k=K)],
                "lexical": lambda q: [r.chunk_id for r in lexical_retriever.retrieve(q, top_k=K)],
                "rrf": lambda q: [r.chunk_id for r in rrf_service.search(q, top_k=K).results],
                "reranked": lambda q: [r.chunk_id for r in reranked_service.search(q, top_k=K).results],
            },
            eval_queries,
        )

        print("\n\n=== Retrieval evaluation (k=%d, %d queries) ===" % (K, len(eval_queries)))
        print(f"{'stage':<10} {'recall@k':>10} {'precision@k':>12} {'mrr':>8} {'hit_rate@k':>12}")
        for m in report.stages:
            print(f"{m.stage:<10} {m.recall_at_k:>10.3f} {m.precision_at_k:>12.3f} {m.mrr:>8.3f} {m.hit_rate_at_k:>12.3f}")

        # Sanity assertions — not hand-invented targets, just structural
        # guarantees every stage must satisfy on this corpus.
        for m in report.stages:
            assert 0.0 <= m.recall_at_k <= 1.0
            assert 0.0 <= m.mrr <= 1.0
            assert m.num_queries == len(eval_queries)
    finally:
        session.close()

    delete_response = eval_client.delete(f"/api/v1/documents/{document_id}")
    assert delete_response.status_code == 204
