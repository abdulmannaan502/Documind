"""Unit + API tests for request/correlation id generation and propagation (Phase 7B)."""
from app.core.middleware import REQUEST_ID_HEADER
from app.core.request_context import generate_request_id, get_request_id, normalize_request_id, set_request_id


class TestRequestIdHelpers:
    def test_generate_request_id_is_a_nonempty_string(self):
        rid = generate_request_id()
        assert isinstance(rid, str) and rid

    def test_generate_request_id_is_unique_per_call(self):
        assert generate_request_id() != generate_request_id()

    def test_normalize_accepts_a_sane_client_supplied_id(self):
        assert normalize_request_id("abc-123.xyz_789") == "abc-123.xyz_789"

    def test_normalize_generates_a_new_id_when_none_supplied(self):
        rid = normalize_request_id(None)
        assert rid

    def test_normalize_rejects_absurdly_long_ids(self):
        too_long = "a" * 500
        rid = normalize_request_id(too_long)
        assert rid != too_long
        assert len(rid) < 200

    def test_normalize_rejects_ids_with_unsafe_characters(self):
        rid = normalize_request_id("<script>alert(1)</script>")
        assert "<" not in rid and ">" not in rid

    def test_get_request_id_outside_a_request_context_is_none_or_previous(self, monkeypatch):
        # Directly exercises the contextvar plumbing, independent of any
        # HTTP request.
        set_request_id("manually-set-id")
        assert get_request_id() == "manually-set-id"


class TestRequestIdMiddleware:
    def test_response_includes_a_generated_request_id_header_when_none_supplied(self, client):
        response = client.get("/api/v1/health")
        assert REQUEST_ID_HEADER in response.headers
        assert response.headers[REQUEST_ID_HEADER]

    def test_client_supplied_request_id_is_echoed_back(self, client):
        response = client.get("/api/v1/health", headers={REQUEST_ID_HEADER: "my-custom-id-42"})
        assert response.headers[REQUEST_ID_HEADER] == "my-custom-id-42"

    def test_two_requests_without_a_supplied_id_get_different_ids(self, client):
        r1 = client.get("/api/v1/health")
        r2 = client.get("/api/v1/health")
        assert r1.headers[REQUEST_ID_HEADER] != r2.headers[REQUEST_ID_HEADER]

    def test_error_response_body_includes_the_request_id(self, client):
        response = client.get(
            "/api/v1/documents/00000000-0000-0000-0000-000000000000",
            headers={REQUEST_ID_HEADER: "err-correlation-test"},
        )
        assert response.status_code == 404
        assert response.json()["request_id"] == "err-correlation-test"

    def test_unsafe_client_supplied_id_is_not_echoed_verbatim(self, client):
        response = client.get("/api/v1/health", headers={REQUEST_ID_HEADER: "a" * 500})
        echoed = response.headers[REQUEST_ID_HEADER]
        assert echoed != "a" * 500
