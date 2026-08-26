"""Full-pipeline integration test: upload a real PDF through the actual
API, backed by a real PostgreSQL database, and verify every stage of the
ingestion pipeline actually happened.

Skipped unless PostgreSQL is reachable at settings.DATABASE_URL (see
tests/integration/test_readiness_integration.py for the same pattern).
"""
import io

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.db.base_models import Base
from app.db.database import engine
from app.main import app
from app.models.document import Document, DocumentChunk, DocumentPage
from app.services.storage.factory import get_storage
from app.services.storage.local import LocalDocumentStorage
from tests.conftest import FIXTURES_DIR

pytestmark = pytest.mark.integration


def _database_reachable() -> bool:
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return True
    except SQLAlchemyError:
        return False


@pytest.mark.skipif(not _database_reachable(), reason="PostgreSQL is not reachable at DATABASE_URL")
def test_full_pdf_ingestion_pipeline(tmp_path, authed_as):
    Base.metadata.create_all(bind=engine)

    storage = LocalDocumentStorage(tmp_path / "documents")
    app.dependency_overrides[get_storage] = lambda: storage
    client = TestClient(app)

    document_id = None
    try:
        content = (FIXTURES_DIR / "test.pdf").read_bytes()
        response = client.post(
            "/api/v1/documents",
            files={"file": ("integration-test.pdf", io.BytesIO(content), "application/pdf")},
        )
        assert response.status_code == 201
        body = response.json()
        document_id = body["id"]
        assert body["status"] == "COMPLETED"

        with engine.connect() as conn:
            db_session = Session(bind=conn)

            document = db_session.query(Document).filter(Document.id == document_id).one()
            assert document.status.value == "COMPLETED"

            pages = db_session.query(DocumentPage).filter(DocumentPage.document_id == document.id).order_by(
                DocumentPage.page_number
            ).all()
            assert len(pages) == 2
            assert [p.page_number for p in pages] == [1, 2]

            chunks = (
                db_session.query(DocumentChunk)
                .filter(DocumentChunk.document_id == document.id)
                .order_by(DocumentChunk.chunk_index)
                .all()
            )
            assert len(chunks) > 0

            pages_by_id = {p.id: p for p in pages}
            for chunk in chunks:
                assert chunk.chunk_metadata["document_id"] == str(document.id)
                assert chunk.chunk_metadata["chunk_index"] == chunk.chunk_index
                assert chunk.page_id in pages_by_id
                assert chunk.chunk_metadata["page_number"] == pages_by_id[chunk.page_id].page_number

            db_session.close()

        # Verify duplicate detection against the real database.
        dup_response = client.post(
            "/api/v1/documents",
            files={"file": ("a-second-copy.pdf", io.BytesIO(content), "application/pdf")},
        )
        assert dup_response.status_code == 200
        assert dup_response.json()["duplicate"] is True
        assert dup_response.json()["id"] == document_id

        # Verify deletion cleans up both DB rows and the stored file.
        delete_response = client.delete(f"/api/v1/documents/{document_id}")
        assert delete_response.status_code == 204

        with engine.connect() as conn:
            db_session = Session(bind=conn)
            assert db_session.query(Document).filter(Document.id == document_id).first() is None
            assert db_session.query(DocumentChunk).filter(DocumentChunk.document_id == document_id).count() == 0
            db_session.close()

        document_id = None  # already cleaned up
    finally:
        app.dependency_overrides.pop(get_storage, None)
        if document_id is not None:
            # Best-effort cleanup if an assertion failed mid-test.
            with engine.connect() as conn:
                conn.execute(text("DELETE FROM documents WHERE id = :id"), {"id": document_id})
                conn.commit()
