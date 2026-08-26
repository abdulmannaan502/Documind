"""Tests for the centralized error-handling JSON shape."""
import asyncio
import json

from fastapi.exceptions import RequestValidationError
from fastapi.testclient import TestClient
from starlette.requests import Request

from app.core.errors import unhandled_exception_handler, validation_exception_handler
from app.main import app

client = TestClient(app)


def _fake_request() -> Request:
    return Request({"type": "http", "method": "GET", "path": "/x", "headers": []})


def test_unmatched_route_returns_structured_error():
    response = client.get("/this-route-does-not-exist")
    assert response.status_code == 404
    body = response.json()
    assert body["error"]["code"] == "HTTP_ERROR"
    assert "message" in body["error"]
    assert body["error"]["details"] == {}


def test_validation_error_returns_structured_format():
    exc = RequestValidationError(errors=[{"loc": ("query", "x"), "msg": "field required", "type": "missing"}])
    response = asyncio.run(validation_exception_handler(_fake_request(), exc))
    assert response.status_code == 422

    body = json.loads(response.body)
    assert body["error"]["code"] == "VALIDATION_ERROR"
    assert body["error"]["message"] == "Invalid request"
    assert "errors" in body["error"]["details"]


def test_unhandled_exception_returns_structured_format_without_internals():
    response = asyncio.run(unhandled_exception_handler(_fake_request(), RuntimeError("db password is hunter2")))
    assert response.status_code == 500

    body = json.loads(response.body)
    assert body["error"]["code"] == "INTERNAL_SERVER_ERROR"
    assert "hunter2" not in json.dumps(body)
