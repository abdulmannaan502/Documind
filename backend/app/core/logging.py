"""Structured logging configuration.

Configures the root logger with a consistent, timestamped format driven by
LOG_LEVEL. Deliberately simple (stdlib logging, no external dependency) —
sufficient for local development and container log collection anywhere.

Every log record gets a `request_id` field (via RequestIDLogFilter,
reading the same contextvar the request middleware sets) so any log line
emitted while handling a request — from any module, at any layer of the
pipeline — can be correlated back to that request. Outside a request
(startup/shutdown, background work) it renders as "-".

What must NEVER be logged (enforced by convention at each call site, not
by this module): API keys, document text, user queries, generated
answers, embeddings, full prompts. Log only safe metadata — ids, counts,
durations, model names, status/error codes.
"""
import logging
import sys

from app.core.config import get_settings
from app.core.request_context import get_request_id

LOG_FORMAT = "%(asctime)s | %(levelname)-8s | %(name)s | request_id=%(request_id)s | %(message)s"
DATE_FORMAT = "%Y-%m-%dT%H:%M:%S%z"


class RequestIDLogFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        record.request_id = get_request_id() or "-"
        return True


def configure_logging() -> None:
    """Configure the root logger. Safe to call more than once."""
    settings = get_settings()

    root = logging.getLogger()
    root.setLevel(settings.LOG_LEVEL.upper())

    # Avoid duplicate handlers if called more than once (e.g. in tests).
    if root.handlers:
        return

    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(logging.Formatter(LOG_FORMAT, datefmt=DATE_FORMAT))
    handler.addFilter(RequestIDLogFilter())
    root.addHandler(handler)

    # Quiet noisy third-party loggers down to the app's own level intent.
    logging.getLogger("uvicorn.access").setLevel(logging.WARNING)
