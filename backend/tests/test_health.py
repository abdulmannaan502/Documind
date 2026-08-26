"""Smoke tests for the health endpoints (no database dependency)."""
from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_v1_health_returns_200():
    response = client.get("/api/v1/health")
    assert response.status_code == 200


def test_v1_health_returns_healthy_status():
    response = client.get("/api/v1/health")
    assert response.json() == {"status": "healthy"}


def test_legacy_health_still_works():
    """Phase 0's unversioned /health endpoint must keep working."""
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "healthy"}


def test_root_returns_service_info():
    response = client.get("/")
    assert response.status_code == 200
    body = response.json()
    assert body["service"] == "DocuMind"
    assert body["status"] == "running"
