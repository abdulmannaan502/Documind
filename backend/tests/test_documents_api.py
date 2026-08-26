"""API tests for the document ingestion endpoints.

Runs against an in-memory SQLite database and temp-dir storage (see
tests/conftest.py) — no external services required.
"""
import io
import uuid

import pytest

from app.models.document import Document, DocumentChunk, DocumentPage
from tests.conftest import FIXTURES_DIR


def _upload(client, filename: str, content: bytes, content_type: str):
    return client.post(
        "/api/v1/documents",
        files={"file": (filename, io.BytesIO(content), content_type)},
    )


class TestUpload:
    def test_upload_pdf_succeeds_and_completes_synchronously(self, client):
        content = (FIXTURES_DIR / "test.pdf").read_bytes()
        response = _upload(client, "test.pdf", content, "application/pdf")

        assert response.status_code == 201
        body = response.json()
        assert body["filename"] == "test.pdf"
        assert body["status"] == "COMPLETED"
        assert body["checksum"]
        assert body["created_at"]
        assert body["page_count"] == 2
        assert body["chunk_count"] > 0
        assert body["duplicate"] is False

    def test_upload_docx_succeeds(self, client):
        content = (FIXTURES_DIR / "test.docx").read_bytes()
        response = _upload(
            client,
            "test.docx",
            content,
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        )
        assert response.status_code == 201
        assert response.json()["status"] == "COMPLETED"

    def test_upload_txt_succeeds(self, client):
        content = (FIXTURES_DIR / "test.txt").read_bytes()
        response = _upload(client, "test.txt", content, "text/plain")
        assert response.status_code == 201
        assert response.json()["status"] == "COMPLETED"

    def test_upload_markdown_succeeds(self, client):
        content = (FIXTURES_DIR / "test.md").read_bytes()
        response = _upload(client, "test.md", content, "text/markdown")
        assert response.status_code == 201
        assert response.json()["status"] == "COMPLETED"

    def test_response_never_includes_internal_storage_filename(self, client, db_session):
        content = (FIXTURES_DIR / "test.txt").read_bytes()
        response = _upload(client, "test.txt", content, "text/plain")
        body = response.json()

        document = db_session.query(Document).filter(Document.id == uuid.UUID(body["id"])).one()
        assert document.filename not in response.text
        assert "storage" not in body

    def test_upload_rejects_unsupported_file_type(self, client):
        response = _upload(client, "malware.exe", b"not a real exe", "application/octet-stream")

        assert response.status_code == 415
        body = response.json()
        assert body["error"]["code"] == "UNSUPPORTED_FILE_TYPE"

    def test_upload_rejects_oversized_file(self, client_with_tiny_upload_limit):
        content = (FIXTURES_DIR / "test.txt").read_bytes()
        response = _upload(client_with_tiny_upload_limit, "test.txt", content, "text/plain")

        assert response.status_code == 413
        assert response.json()["error"]["code"] == "FILE_TOO_LARGE"

    def test_duplicate_upload_returns_existing_document(self, client):
        content = (FIXTURES_DIR / "test.txt").read_bytes()
        first = _upload(client, "test.txt", content, "text/plain")
        second = _upload(client, "test-renamed-copy.txt", content, "text/plain")

        assert first.status_code == 201
        assert second.status_code == 200
        assert second.json()["duplicate"] is True
        assert second.json()["id"] == first.json()["id"]
        # The duplicate response describes the *original* upload, not the
        # second call's filename.
        assert second.json()["filename"] == "test.txt"

    def test_duplicate_upload_does_not_create_a_second_database_row(self, client, db_session):
        content = (FIXTURES_DIR / "test.txt").read_bytes()
        _upload(client, "a.txt", content, "text/plain")
        _upload(client, "b.txt", content, "text/plain")

        assert db_session.query(Document).count() == 1


class TestList:
    def test_list_returns_metadata_only_no_chunk_text(self, client):
        content = (FIXTURES_DIR / "test.txt").read_bytes()
        _upload(client, "test.txt", content, "text/plain")

        response = client.get("/api/v1/documents")
        assert response.status_code == 200
        body = response.json()
        assert body["total"] == 1
        assert len(body["items"]) == 1
        item = body["items"][0]
        assert "text" not in item
        assert "chunks" not in item

    def test_list_is_paginated(self, client):
        for i in range(3):
            client.post(
                "/api/v1/documents",
                files={"file": (f"doc{i}.txt", io.BytesIO(f"unique content {i}".encode()), "text/plain")},
            )

        response = client.get("/api/v1/documents", params={"limit": 2, "offset": 0})
        body = response.json()
        assert body["total"] == 3
        assert len(body["items"]) == 2
        assert body["limit"] == 2
        assert body["offset"] == 0


class TestGet:
    def test_get_existing_document(self, client):
        content = (FIXTURES_DIR / "test.pdf").read_bytes()
        upload_response = _upload(client, "test.pdf", content, "application/pdf")
        document_id = upload_response.json()["id"]

        response = client.get(f"/api/v1/documents/{document_id}")
        assert response.status_code == 200
        assert response.json()["id"] == document_id

    def test_get_nonexistent_document_returns_404(self, client):
        response = client.get("/api/v1/documents/00000000-0000-0000-0000-000000000000")
        assert response.status_code == 404
        assert response.json()["error"]["code"] == "DOCUMENT_NOT_FOUND"


class TestDownload:
    def test_download_returns_original_bytes_and_content_type(self, client):
        content = (FIXTURES_DIR / "test.pdf").read_bytes()
        upload_response = _upload(client, "test.pdf", content, "application/pdf")
        document_id = upload_response.json()["id"]

        response = client.get(f"/api/v1/documents/{document_id}/download")
        assert response.status_code == 200
        assert response.content == content
        assert response.headers["content-type"] == "application/pdf"
        assert "test.pdf" in response.headers["content-disposition"]

    def test_download_nonexistent_document_returns_404(self, client):
        response = client.get("/api/v1/documents/00000000-0000-0000-0000-000000000000/download")
        assert response.status_code == 404
        assert response.json()["error"]["code"] == "DOCUMENT_NOT_FOUND"

    def test_download_never_reveals_internal_storage_key(self, client, db_session):
        content = (FIXTURES_DIR / "test.pdf").read_bytes()
        upload_response = _upload(client, "test.pdf", content, "application/pdf")
        document_id = upload_response.json()["id"]

        document = db_session.query(Document).filter(Document.id == uuid.UUID(document_id)).one()
        response = client.get(f"/api/v1/documents/{document_id}/download")
        assert document.filename not in response.headers["content-disposition"]

    def test_user_cannot_download_another_users_document(self, client, make_completed_document, make_user):
        other_user = make_user()
        other_doc = make_completed_document(owner_id=other_user.id)

        # Must 404 on the ownership check before ever touching storage —
        # this document's stored file doesn't even exist on disk, which
        # would otherwise surface as a 500, not the 404 this test expects.
        response = client.get(f"/api/v1/documents/{other_doc.id}/download")
        assert response.status_code == 404
        assert response.json()["error"]["code"] == "DOCUMENT_NOT_FOUND"


class TestDelete:
    def test_delete_removes_database_records_and_stored_file(self, client, db_session, storage):
        content = (FIXTURES_DIR / "test.pdf").read_bytes()
        upload_response = _upload(client, "test.pdf", content, "application/pdf")
        document_id = upload_response.json()["id"]

        document_uuid = uuid.UUID(document_id)
        document = db_session.query(Document).filter(Document.id == document_uuid).one()
        storage_key = document.filename
        assert storage.read(storage_key) == content  # file exists before delete

        delete_response = client.delete(f"/api/v1/documents/{document_id}")
        assert delete_response.status_code == 204

        assert db_session.query(Document).filter(Document.id == document_uuid).first() is None
        assert db_session.query(DocumentPage).filter(DocumentPage.document_id == document_uuid).count() == 0
        assert db_session.query(DocumentChunk).filter(DocumentChunk.document_id == document_uuid).count() == 0

        with pytest.raises(FileNotFoundError):
            storage.read(storage_key)

    def test_delete_nonexistent_document_returns_404(self, client):
        response = client.delete("/api/v1/documents/00000000-0000-0000-0000-000000000000")
        assert response.status_code == 404
        assert response.json()["error"]["code"] == "DOCUMENT_NOT_FOUND"
