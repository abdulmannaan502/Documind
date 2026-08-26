"""Authentication API: register, login, current-user profile.

Thin by design — all hashing/token logic lives in app.auth.service and
app.core.security. Registration and login are rate-limited per client IP
(app.core.concurrency.FixedWindowRateLimiter) to blunt trivial brute-force
attempts without inventing distributed infrastructure this project
doesn't otherwise need.
"""
import logging

from fastapi import APIRouter, Depends, Request, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_active_user
from app.auth.exceptions import DuplicateEmailError, InvalidCredentialsError, WeakPasswordError
from app.auth.service import AuthService
from app.core.concurrency import FixedWindowRateLimiter, TooManyRequestsError, get_auth_rate_limiter
from app.core.config import Settings, get_settings
from app.core.errors import APIError
from app.db.database import get_db
from app.models.user import User
from app.schemas.auth import LoginRequest, RegisterRequest, TokenResponse, UserResponse

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/auth", tags=["auth"])


def get_auth_service(
    db: Session = Depends(get_db), settings: Settings = Depends(get_settings)
) -> AuthService:
    return AuthService(db, settings)


def _rate_limit(request: Request, limiter: FixedWindowRateLimiter, action: str) -> None:
    client_key = request.client.host if request.client else "unknown"
    try:
        limiter.check(f"{action}:{client_key}")
    except TooManyRequestsError as exc:
        raise APIError(status.HTTP_429_TOO_MANY_REQUESTS, "TOO_MANY_AUTH_ATTEMPTS", str(exc))


@router.post("/register", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
def register(
    request: Request,
    body: RegisterRequest,
    service: AuthService = Depends(get_auth_service),
    limiter: FixedWindowRateLimiter = Depends(get_auth_rate_limiter),
) -> UserResponse:
    _rate_limit(request, limiter, "register")
    try:
        user = service.register(email=body.email, password=body.password)
    except WeakPasswordError as exc:
        raise APIError(status.HTTP_422_UNPROCESSABLE_ENTITY, "WEAK_PASSWORD", str(exc))
    except DuplicateEmailError as exc:
        raise APIError(status.HTTP_409_CONFLICT, "EMAIL_ALREADY_REGISTERED", str(exc))
    return UserResponse.from_model(user)


@router.post("/login", response_model=TokenResponse)
def login(
    request: Request,
    body: LoginRequest,
    service: AuthService = Depends(get_auth_service),
    limiter: FixedWindowRateLimiter = Depends(get_auth_rate_limiter),
) -> TokenResponse:
    _rate_limit(request, limiter, "login")
    try:
        user = service.authenticate(email=body.email, password=body.password)
    except InvalidCredentialsError as exc:
        # Same code/message whether the account doesn't exist or the
        # password is wrong — see AuthService.authenticate's docstring.
        raise APIError(status.HTTP_401_UNAUTHORIZED, "INVALID_CREDENTIALS", str(exc))

    access_token, expires_in = service.issue_access_token(user)
    logger.info("user logged in user_id=%s", user.id)
    return TokenResponse(access_token=access_token, expires_in=expires_in)


@router.get("/me", response_model=UserResponse)
def me(current_user: User = Depends(get_current_active_user)) -> UserResponse:
    return UserResponse.from_model(current_user)
