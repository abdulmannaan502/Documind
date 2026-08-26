"""API tests for the indexing endpoints, against the fake embedding provider/vector store."""
import uuid

from app.models.document import Document, DocumentStatus


class TestIndexEndpoint:
    def test_index_document_success(self, client, make_completed_document, vector_store):
        document = make_completed_document(chunk_count=4)

        response = client.post(f"/api/v1/documents/{document.id}/index")

        assert response.status_code == 200
        body = response.json()
        assert body["document_id"] == str(document.id)
        assert body["status"] == "completed"
        assert body["indexed_chunks"] == 4
        assert body["failed_chunks"] == 0
        assert body["embedding_model"] == "fake-embedding-model"
        assert vector_store.count() == 4

    def test_index_nonexistent_document_returns_404(self, client):
        response = client.post(f"/api/v1/documents/{uuid.uuid4()}/index")
        assert response.status_code == 404
        assert response.json()["error"]["code"] == "DOCUMENT_NOT_FOUND"

    def test_index_document_not_completed_returns_409(self, client, db_session, test_user):
        document = Document(
            filename="x.txt",
            original_filename="x.txt",
            content_type="text/plain",
            file_size=10,
            checksum=uuid.uuid4().hex,
            status=DocumentStatus.PROCESSING,
            owner_id=test_user.id,
        )
        db_session.add(document)
        db_session.commit()

        response = client.post(f"/api/v1/documents/{document.id}/index")
        assert response.status_code == 409
        assert response.json()["error"]["code"] == "DOCUMENT_NOT_INDEXABLE"

    def test_reindexing_via_api_does_not_duplicate_vectors(self, client, make_completed_document, vector_store):
        document = make_completed_document(chunk_count=3)

        first = client.post(f"/api/v1/documents/{document.id}/index")
        second = client.post(f"/api/v1/documents/{document.id}/index")

        assert first.status_code == 200
        assert second.status_code == 200
        assert vector_store.count() == 3  # not 6

    def test_index_response_never_exposes_raw_vectors(self, client, make_completed_document):
        document = make_completed_document(chunk_count=2)
        response = client.post(f"/api/v1/documents/{document.id}/index")
        body = response.json()
        assert "vector" not in body
        assert "vectors" not in body
        assert "embedding" not in body


class TestIndexStatusEndpoint:
    def test_status_before_indexing(self, client, make_completed_document):
        document = make_completed_document(chunk_count=3)

        response = client.get(f"/api/v1/documents/{document.id}/index-status")

        assert response.status_code == 200
        body = response.json()
        assert body["total_chunks"] == 3
        assert body["pending"] == 3
        assert body["indexed"] == 0
        assert body["failed"] == 0

    def test_status_after_indexing(self, client, make_completed_document):
        document = make_completed_document(chunk_count=3)
        client.post(f"/api/v1/documents/{document.id}/index")

        response = client.get(f"/api/v1/documents/{document.id}/index-status")
        body = response.json()
        assert body["pending"] == 0
        assert body["indexed"] == 3

    def test_status_for_nonexistent_document_returns_404(self, client):
        response = client.get(f"/api/v1/documents/{uuid.uuid4()}/index-status")
        assert response.status_code == 404
        assert response.json()["error"]["code"] == "DOCUMENT_NOT_FOUND"


class TestDeleteSynchronizesVectors:
    def test_deleting_a_document_removes_its_vectors(self, client, make_completed_document, vector_store):
        document = make_completed_document(chunk_count=3)
        client.post(f"/api/v1/documents/{document.id}/index")
        assert vector_store.count() == 3

        response = client.delete(f"/api/v1/documents/{document.id}")

        assert response.status_code == 204
        assert vector_store.count() == 0

    def test_deleting_a_never_indexed_document_still_succeeds(self, client, make_completed_document, vector_store):
        document = make_completed_document(chunk_count=2)
        response = client.delete(f"/api/v1/documents/{document.id}")
        assert response.status_code == 204
        assert vector_store.count() == 0

    def test_deleting_a_never_indexed_document_succeeds_even_if_qdrant_is_down(
        self, db_session, storage, embedding_provider, make_completed_document, test_user
    ):
        """A document with only PENDING chunks has nothing in Qdrant to
        clean up, so deleting it must not depend on Qdrant being up."""
        from fastapi.testclient import TestClient

        from app.api.deps import get_current_active_user, get_indexing_service, get_ingestion_service
        from app.db.database import get_db
        from app.indexing.service import IndexingService
        from app.ingestion.service import IngestionService
        from app.main import app
        from app.services.vectorstore.exceptions import VectorStoreUnavailableError

        class _AlwaysDownVectorStore:
            def create_collection(self, *, dimension):
                raise VectorStoreUnavailableError("simulated outage")

            def delete_collection(self):
                raise VectorStoreUnavailableError("simulated outage")

            def upsert(self, points):
                raise VectorStoreUnavailableError("simulated outage")

            def delete(self, point_ids):
                raise VectorStoreUnavailableError("simulated outage")

            def count(self):
                raise VectorStoreUnavailableError("simulated outage")

        document = make_completed_document(chunk_count=2)

        app.dependency_overrides[get_db] = lambda: db_session
        app.dependency_overrides[get_ingestion_service] = lambda: IngestionService(db_session, storage)
        app.dependency_overrides[get_indexing_service] = lambda: IndexingService(
            db_session, embedding_provider, _AlwaysDownVectorStore()
        )
        app.dependency_overrides[get_current_active_user] = lambda: test_user
        try:
            response = TestClient(app).delete(f"/api/v1/documents/{document.id}")
        finally:
            app.dependency_overrides.pop(get_db, None)
            app.dependency_overrides.pop(get_ingestion_service, None)
            app.dependency_overrides.pop(get_indexing_service, None)
            app.dependency_overrides.pop(get_current_active_user, None)

        assert response.status_code == 204
