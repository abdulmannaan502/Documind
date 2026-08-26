"""Full-pipeline integration test: upload -> ingestion -> index endpoint ->
Qdrant -> index status, all against real PostgreSQL and real Qdrant.

Skipped unless both are reachable. Uses the real, configured embedding
provider too (BAAI/bge-small-en-v1.5 by default) — the first run pays the
one-time model download/load cost.
"""
import io
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.db.base_models import Base
from app.db.database import engine
from app.main import app
from app.services.storage.factory import get_storage
from app.services.storage.local import LocalDocumentStorage
from app.services.vectorstore.exceptions import VectorStoreUnavailableError
from app.services.vectorstore.factory import get_vector_store
from app.services.vectorstore.qdrant import QdrantVectorStore
from tests.conftest import FIXTURES_DIR

pytestmark = pytest.mark.integration


def _database_reachable() -> bool:
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return True
    except SQLAlchemyError:
        return False


def _qdrant_reachable() -> bool:
    from app.core.config import get_settings

    try:
        QdrantVectorStore(get_settings().QDRANT_URL, "documind_connectivity_check").count()
        return True
    except VectorStoreUnavailableError:
        return False


pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(not _database_reachable(), reason="PostgreSQL is not reachable at DATABASE_URL"),
    pytest.mark.skipif(not _qdrant_reachable(), reason="Qdrant is not reachable at QDRANT_URL"),
]


@pytest.mark.model  # also downloads/loads the real embedding model
def test_upload_ingest_index_and_verify_in_qdrant(tmp_path, authed_as):
    Base.metadata.create_all(bind=engine)

    from app.core.config import get_settings

    settings = get_settings()
    collection_name = f"documind_test_{uuid.uuid4().hex[:8]}"
    test_store = QdrantVectorStore(settings.QDRANT_URL, collection_name)

    storage = LocalDocumentStorage(tmp_path / "documents")
    app.dependency_overrides[get_storage] = lambda: storage
    app.dependency_overrides[get_vector_store] = lambda: test_store
    client = TestClient(app)

    document_id = None
    try:
        content = (FIXTURES_DIR / "test.pdf").read_bytes()
        upload_response = client.post(
            "/api/v1/documents",
            files={"file": ("indexing-integration-test.pdf", io.BytesIO(content), "application/pdf")},
        )
        assert upload_response.status_code == 201
        document_id = upload_response.json()["id"]
        assert upload_response.json()["status"] == "COMPLETED"
        assert upload_response.json()["chunk_count"] > 0

        status_before = client.get(f"/api/v1/documents/{document_id}/index-status")
        assert status_before.status_code == 200
        assert status_before.json()["pending"] == status_before.json()["total_chunks"]
        assert status_before.json()["indexed"] == 0

        index_response = client.post(f"/api/v1/documents/{document_id}/index")
        assert index_response.status_code == 200
        index_body = index_response.json()
        assert index_body["status"] == "completed"
        assert index_body["failed_chunks"] == 0
        assert index_body["indexed_chunks"] == status_before.json()["total_chunks"]

        expected_count = index_body["indexed_chunks"]
        assert test_store.count() == expected_count

        status_after = client.get(f"/api/v1/documents/{document_id}/index-status")
        assert status_after.json()["indexed"] == expected_count
        assert status_after.json()["pending"] == 0

        # Re-index: point count in Qdrant must not increase.
        reindex_response = client.post(f"/api/v1/documents/{document_id}/index")
        assert reindex_response.status_code == 200
        assert test_store.count() == expected_count

        # Delete: Qdrant vectors must be gone too.
        delete_response = client.delete(f"/api/v1/documents/{document_id}")
        assert delete_response.status_code == 204
        assert test_store.count() == 0
        document_id = None
    finally:
        app.dependency_overrides.pop(get_storage, None)
        app.dependency_overrides.pop(get_vector_store, None)
        test_store.delete_collection()
        if document_id is not None:
            with engine.connect() as conn:
                conn.execute(text("DELETE FROM documents WHERE id = :id"), {"id": document_id})
                conn.commit()
