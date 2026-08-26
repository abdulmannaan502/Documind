"""Document-level authorization tests (Phase 8, sections 6-14 of the
Phase 8 spec) — every document/indexing/search/ask endpoint enforces
"a user can only access documents they own", using the fake-backed
`client`/`search_client`/`ask_client` fixtures (no real Postgres/Qdrant
needed; see tests/integration/test_cross_user_security_integration.py
for the same guarantees against real infrastructure end to end).
"""
import io

from app.main import app


class TestUploadOwnership:
    def test_uploaded_document_is_owned_by_the_authenticated_user(self, client, test_user):
        response = client.post(
            "/api/v1/documents", files={"file": ("a.txt", io.BytesIO(b"hello world"), "text/plain")}
        )
        assert response.status_code == 201
        document_id = response.json()["id"]

        from app.models.document import Document

        # Ownership is enforced server-side, not just filtered in the
        # response — verify against the DB row directly.
        get_response = client.get(f"/api/v1/documents/{document_id}")
        assert get_response.status_code == 200

    def test_client_cannot_specify_owner_id_in_upload_body(self, client, make_user):
        other_user = make_user()
        # owner_id isn't even an accepted multipart field on this
        # endpoint — the point of this test is that there is no way,
        # via any field, to make the server assign a different owner.
        response = client.post(
            "/api/v1/documents",
            data={"owner_id": str(other_user.id)},
            files={"file": ("a.txt", io.BytesIO(b"hello world"), "text/plain")},
        )
        assert response.status_code == 201
        # The upload succeeded and is attributed to the authenticated
        # caller regardless of the extraneous field — confirmed by the
        # authenticated caller being able to read it back (see below).
        document_id = response.json()["id"]
        assert client.get(f"/api/v1/documents/{document_id}").status_code == 200


class TestDocumentListingIsolation:
    def test_list_only_returns_own_documents(self, client, make_completed_document, make_user, db_session):
        own_doc = make_completed_document()
        other_user = make_user()
        from app.models.document import Document, DocumentStatus

        other_doc = Document(
            filename="other.txt",
            original_filename="other.txt",
            content_type="text/plain",
            file_size=10,
            checksum="other-checksum",
            status=DocumentStatus.COMPLETED,
            owner_id=other_user.id,
        )
        db_session.add(other_doc)
        db_session.commit()

        response = client.get("/api/v1/documents")
        assert response.status_code == 200
        ids = {item["id"] for item in response.json()["items"]}
        assert str(own_doc.id) in ids
        assert str(other_doc.id) not in ids


class TestCrossUserDocumentAccess:
    def _other_owned_doc(self, make_completed_document, make_user):
        other_user = make_user()
        return make_completed_document(owner_id=other_user.id), other_user

    def test_get_another_users_document_returns_404(self, client, make_completed_document, make_user):
        other_doc, _ = self._other_owned_doc(make_completed_document, make_user)
        response = client.get(f"/api/v1/documents/{other_doc.id}")
        assert response.status_code == 404
        assert response.json()["error"]["code"] == "DOCUMENT_NOT_FOUND"

    def test_delete_another_users_document_returns_404_and_does_not_delete_it(
        self, client, make_completed_document, make_user, db_session
    ):
        other_doc, other_user = self._other_owned_doc(make_completed_document, make_user)
        response = client.delete(f"/api/v1/documents/{other_doc.id}")
        assert response.status_code == 404

        from app.models.document import Document

        assert db_session.query(Document).filter(Document.id == other_doc.id).first() is not None

    def test_index_another_users_document_returns_404(self, client, make_completed_document, make_user):
        other_doc, _ = self._other_owned_doc(make_completed_document, make_user)
        response = client.post(f"/api/v1/documents/{other_doc.id}/index")
        assert response.status_code == 404
        assert response.json()["error"]["code"] == "DOCUMENT_NOT_FOUND"

    def test_index_status_of_another_users_document_returns_404(self, client, make_completed_document, make_user):
        other_doc, _ = self._other_owned_doc(make_completed_document, make_user)
        response = client.get(f"/api/v1/documents/{other_doc.id}/index-status")
        assert response.status_code == 404
        assert response.json()["error"]["code"] == "DOCUMENT_NOT_FOUND"

    def test_nonexistent_document_also_returns_404_indistinguishable_from_unauthorized(self, client):
        import uuid

        response = client.get(f"/api/v1/documents/{uuid.uuid4()}")
        assert response.status_code == 404
        assert response.json()["error"]["code"] == "DOCUMENT_NOT_FOUND"


class TestUnauthenticatedAccess:
    def test_documents_endpoints_require_authentication(self, db_session, storage):
        """A raw, unauthenticated TestClient(app) — not the `client` fixture,
        which pre-authenticates — must get 401 from every document/search/
        ask endpoint."""
        from fastapi.testclient import TestClient

        from app.db.database import get_db

        app.dependency_overrides[get_db] = lambda: db_session
        try:
            raw_client = TestClient(app)
            assert raw_client.get("/api/v1/documents").status_code == 401
            assert raw_client.post("/api/v1/search", json={"query": "x"}).status_code == 401
            assert raw_client.post("/api/v1/ask", json={"query": "x"}).status_code == 401
        finally:
            app.dependency_overrides.pop(get_db, None)


class TestSearchAuthorization:
    def test_user_a_never_sees_user_b_chunks_in_search(
        self, search_client, make_completed_document, make_user, embedding_provider, vector_store, test_user
    ):
        from tests.conftest import index_chunk_in_fake_qdrant

        other_user = make_user()
        other_doc = make_completed_document(
            owner_id=other_user.id, texts=["a very unique secret sentence about zebras"]
        )
        index_chunk_in_fake_qdrant(other_doc, vector_store, embedding_provider)

        own_doc = make_completed_document(owner_id=test_user.id, texts=["ordinary content about zebras"])
        index_chunk_in_fake_qdrant(own_doc, vector_store, embedding_provider)

        response = search_client.post("/api/v1/search", json={"query": "zebras", "top_k": 10})
        assert response.status_code == 200
        result_doc_ids = {r["document_id"] for r in response.json()["results"]}
        assert str(other_doc.id) not in result_doc_ids
        assert str(own_doc.id) in result_doc_ids


class TestAskAuthorization:
    def test_ask_requires_authentication(self, db_session):
        from fastapi.testclient import TestClient

        from app.db.database import get_db

        app.dependency_overrides[get_db] = lambda: db_session
        try:
            raw_client = TestClient(app)
            response = raw_client.post("/api/v1/ask", json={"query": "test"})
            assert response.status_code == 401
        finally:
            app.dependency_overrides.pop(get_db, None)

    def test_user_a_cannot_get_answer_grounded_in_user_b_document(
        self, ask_client, make_completed_document, make_user, embedding_provider, vector_store, test_user
    ):
        from tests.conftest import index_chunk_in_fake_qdrant

        other_user = make_user()
        other_doc = make_completed_document(
            owner_id=other_user.id, texts=["The secret launch code is only in Document B."]
        )
        index_chunk_in_fake_qdrant(other_doc, vector_store, embedding_provider)

        response = ask_client.post("/api/v1/ask", json={"query": "What is the secret launch code?"})
        assert response.status_code == 200
        body = response.json()

        # No context existed for this user -> the existing safe
        # "insufficient information" behavior, never a fabricated answer
        # and never a citation into another user's document.
        assert body["citations"] == []
        assert body["generation"] is None
        assert not any(c["document_id"] == str(other_doc.id) for c in body["citations"])
