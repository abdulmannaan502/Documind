"""Pydantic DTOs for the authentication API.

UserResponse is deliberately the only user-shaped response schema in the
codebase — it never includes hashed_password, and nothing else does
either. RegisterRequest/LoginRequest never accept an id or any
ownership-related field from the client.
"""
import re
import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, field_validator

from app.models.user import User

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class RegisterRequest(BaseModel):
    email: str
    password: str

    @field_validator("email")
    @classmethod
    def _validate_email(cls, value: str) -> str:
        value = value.strip()
        if not _EMAIL_RE.match(value):
            raise ValueError("email must be a valid email address")
        return value

    @field_validator("password")
    @classmethod
    def _validate_password_nonempty(cls, value: str) -> str:
        if not value:
            raise ValueError("password must not be empty")
        return value


class LoginRequest(BaseModel):
    email: str
    password: str


class UserResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    email: str
    is_active: bool
    created_at: datetime

    @classmethod
    def from_model(cls, user: User) -> "UserResponse":
        return cls(id=user.id, email=user.email, is_active=user.is_active, created_at=user.created_at)


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
