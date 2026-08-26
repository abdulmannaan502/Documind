"""API tests for POST /auth/register, POST /auth/login, GET /auth/me
(Phase 8). Uses `auth_client` (no auth dependency override) so the real
token-issuing and token-verification code paths are actually exercised.
"""
import jwt
import pytest

from app.core.config import get_settings


def _register(client, email="user@example.com", password="a-fine-password"):
    return client.post("/api/v1/auth/register", json={"email": email, "password": password})


def _login(client, email="user@example.com", password="a-fine-password"):
    return client.post("/api/v1/auth/login", json={"email": email, "password": password})


class TestRegister:
    def test_register_success(self, auth_client):
        response = _register(auth_client)
        assert response.status_code == 201
        body = response.json()
        assert body["email"] == "user@example.com"
        assert body["is_active"] is True
        assert "id" in body
        # Never leaked, under any key name.
        assert "password" not in body
        assert "hashed_password" not in body

    def test_duplicate_registration_rejected(self, auth_client):
        first = _register(auth_client)
        assert first.status_code == 201
        second = _register(auth_client)
        assert second.status_code == 409
        assert second.json()["error"]["code"] == "EMAIL_ALREADY_REGISTERED"

    def test_duplicate_registration_case_insensitive(self, auth_client):
        _register(auth_client, email="User@Example.com")
        second = _register(auth_client, email="user@example.com")
        assert second.status_code == 409

    def test_password_is_hashed_not_stored_plaintext(self, auth_client, db_session):
        _register(auth_client, email="hash-check@example.com", password="a-fine-password")
        from app.models.user import User

        user = db_session.query(User).filter(User.email == "hash-check@example.com").first()
        assert user is not None
        assert user.hashed_password != "a-fine-password"
        assert user.hashed_password.startswith("$argon2")

    def test_empty_password_rejected(self, auth_client):
        response = auth_client.post("/api/v1/auth/register", json={"email": "x@example.com", "password": ""})
        assert response.status_code == 422

    def test_too_short_password_rejected(self, auth_client):
        response = auth_client.post("/api/v1/auth/register", json={"email": "x@example.com", "password": "short"})
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "WEAK_PASSWORD"

    def test_invalid_email_rejected(self, auth_client):
        response = auth_client.post(
            "/api/v1/auth/register", json={"email": "not-an-email", "password": "a-fine-password"}
        )
        assert response.status_code == 422


class TestLogin:
    def test_login_success_returns_bearer_token(self, auth_client):
        _register(auth_client)
        response = _login(auth_client)
        assert response.status_code == 200
        body = response.json()
        assert body["token_type"] == "bearer"
        assert body["access_token"]
        assert body["expires_in"] == get_settings().JWT_ACCESS_TOKEN_EXPIRE_MINUTES * 60

    def test_wrong_password_rejected(self, auth_client):
        _register(auth_client)
        response = _login(auth_client, password="wrong-password")
        assert response.status_code == 401
        assert response.json()["error"]["code"] == "INVALID_CREDENTIALS"

    def test_nonexistent_account_rejected(self, auth_client):
        response = _login(auth_client, email="nobody@example.com")
        assert response.status_code == 401
        assert response.json()["error"]["code"] == "INVALID_CREDENTIALS"

    def test_nonexistent_and_wrong_password_are_indistinguishable(self, auth_client):
        _register(auth_client)
        wrong_password = _login(auth_client, password="wrong-password")
        no_account = _login(auth_client, email="nobody-else@example.com")
        assert wrong_password.status_code == no_account.status_code == 401
        assert wrong_password.json()["error"]["code"] == no_account.json()["error"]["code"]
        assert wrong_password.json()["error"]["message"] == no_account.json()["error"]["message"]

    def test_token_is_never_logged(self, auth_client, caplog):
        _register(auth_client)
        response = _login(auth_client)
        token = response.json()["access_token"]
        for record in caplog.records:
            assert token not in record.getMessage()


class TestMe:
    def test_me_with_valid_token(self, auth_client):
        _register(auth_client)
        token = _login(auth_client).json()["access_token"]

        response = auth_client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
        assert response.status_code == 200
        assert response.json()["email"] == "user@example.com"

    def test_me_without_token(self, auth_client):
        response = auth_client.get("/api/v1/auth/me")
        assert response.status_code == 401
        assert response.json()["error"]["code"] == "MISSING_TOKEN"

    def test_me_with_malformed_token(self, auth_client):
        response = auth_client.get("/api/v1/auth/me", headers={"Authorization": "Bearer not-a-real-jwt"})
        assert response.status_code == 401
        assert response.json()["error"]["code"] == "TOKEN_INVALID"

    def test_me_with_expired_token(self, auth_client):
        _register(auth_client)
        settings = get_settings()
        import datetime as dt

        expired_payload = {
            "sub": "00000000-0000-0000-0000-000000000000",
            "type": "access",
            "iat": dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=2),
            "exp": dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=1),
        }
        expired_token = jwt.encode(expired_payload, settings.JWT_SECRET_KEY, algorithm=settings.JWT_ALGORITHM)

        response = auth_client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {expired_token}"})
        assert response.status_code == 401
        assert response.json()["error"]["code"] == "TOKEN_EXPIRED"

    def test_me_with_token_signed_by_a_different_key(self, auth_client):
        forged = jwt.encode({"sub": "x", "type": "access"}, "a-completely-different-secret", algorithm="HS256")
        response = auth_client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {forged}"})
        assert response.status_code == 401
        assert response.json()["error"]["code"] == "TOKEN_INVALID"

    def test_me_with_token_for_deleted_user(self, auth_client):
        settings = get_settings()
        import uuid

        token = jwt.encode(
            {
                "sub": str(uuid.uuid4()),
                "type": "access",
                "iat": __import__("datetime").datetime.now(__import__("datetime").timezone.utc),
                "exp": __import__("datetime").datetime.now(__import__("datetime").timezone.utc)
                + __import__("datetime").timedelta(minutes=5),
            },
            settings.JWT_SECRET_KEY,
            algorithm=settings.JWT_ALGORITHM,
        )
        response = auth_client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
        assert response.status_code == 401
        assert response.json()["error"]["code"] == "TOKEN_INVALID"

    def test_protected_endpoint_requires_authentication(self, auth_client):
        response = auth_client.get("/api/v1/documents")
        assert response.status_code == 401
        assert response.json()["error"]["code"] == "MISSING_TOKEN"
