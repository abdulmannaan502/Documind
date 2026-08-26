"""AuthService: registration, login, and token issuance.

This is the one place that touches app.models.user.User for writes. API
routes call into this and nothing else — they must not hash passwords or
query User directly.
"""
import logging

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.auth.exceptions import DuplicateEmailError, InvalidCredentialsError, WeakPasswordError
from app.core.config import Settings
from app.core.security import create_access_token, hash_password, verify_password
from app.models.user import User

logger = logging.getLogger(__name__)


class AuthService:
    def __init__(self, db: Session, settings: Settings) -> None:
        self.db = db
        self.settings = settings

    def register(self, *, email: str, password: str) -> User:
        email = email.strip().lower()
        if len(password) < self.settings.MIN_PASSWORD_LENGTH:
            raise WeakPasswordError(
                f"Password must be at least {self.settings.MIN_PASSWORD_LENGTH} characters long"
            )

        existing = self.db.query(User).filter(User.email == email).first()
        if existing is not None:
            raise DuplicateEmailError(f"Email {email!r} is already registered")

        user = User(email=email, hashed_password=hash_password(password), is_active=True)
        self.db.add(user)
        try:
            self.db.commit()
        except IntegrityError as exc:
            # Lost a race against a concurrent registration of the same email.
            self.db.rollback()
            raise DuplicateEmailError(f"Email {email!r} is already registered") from exc
        self.db.refresh(user)
        logger.info("user registered user_id=%s", user.id)
        return user

    def authenticate(self, *, email: str, password: str) -> User:
        """Raises InvalidCredentialsError for both a nonexistent account and
        a wrong password — deliberately indistinguishable to the caller."""
        email = email.strip().lower()
        user = self.db.query(User).filter(User.email == email).first()
        if user is None:
            # Still run a hash verification against a dummy hash so a
            # nonexistent-account response takes about as long as a
            # wrong-password one (a cheap timing-based enumeration defense).
            verify_password(password, "$argon2id$v=19$m=65536,t=3,p=4$c29tZXNhbHQ$AAAAAAAAAAAAAAAAAAAAAA")
            raise InvalidCredentialsError("Invalid email or password")

        if not verify_password(password, user.hashed_password):
            raise InvalidCredentialsError("Invalid email or password")

        if not user.is_active:
            raise InvalidCredentialsError("Invalid email or password")

        return user

    def issue_access_token(self, user: User) -> tuple[str, int]:
        return create_access_token(user_id=user.id, settings=self.settings)
