"""Baseline security response headers (Phase 8).

Deliberately minimal — this is a JSON API with no browser-rendered HTML
of its own, so headers aimed at mitigating XSS/clickjacking in rendered
pages (CSP script-src, X-XSS-Protection) don't apply. What's still
relevant for any API response:

- X-Content-Type-Options: nosniff — stops a browser from MIME-sniffing a
  JSON response as something executable if it's ever loaded directly.
- X-Frame-Options: DENY — an API has no legitimate reason to be framed.
- Referrer-Policy: no-referrer — don't leak request URLs (which may
  contain document ids) via the Referer header on any outbound link from
  API-adjacent tooling (e.g. /docs).
"""
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.types import ASGIApp


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    def __init__(self, app: ASGIApp) -> None:
        super().__init__(app)

    async def dispatch(self, request: Request, call_next):
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        return response
