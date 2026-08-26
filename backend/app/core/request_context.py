"""Per-request correlation id, propagated via a contextvar.

A contextvar (not a global/thread-local) is what makes this safe under
Starlette's async request handling — each request gets its own isolated
value even though handlers may run on a shared thread pool.
"""
import re
import uuid
from contextvars import ContextVar

_request_id: ContextVar[str | None] = ContextVar("request_id", default=None)

# A client-supplied X-Request-ID is trusted for correlation purposes only
# (never used in a filesystem path, query, etc.) but still loosely
# validated so an absurd/oversized header can't bloat every log line for
# a request's lifetime.
_VALID_REQUEST_ID = re.compile(r"^[A-Za-z0-9_.-]{1,128}$")


def generate_request_id() -> str:
    return uuid.uuid4().hex


def normalize_request_id(candidate: str | None) -> str:
    """Return `candidate` if it looks like a sane id, else generate a new one."""
    if candidate and _VALID_REQUEST_ID.match(candidate):
        return candidate
    return generate_request_id()


def set_request_id(request_id: str) -> None:
    _request_id.set(request_id)


def get_request_id() -> str | None:
    """The current request's id, or None outside of a request (e.g. at startup)."""
    return _request_id.get()
