"""Backwards-compatible root-level health endpoint.

Phase 0 exposed GET /health directly (no version prefix). Phase 1 moves
the canonical endpoint to GET /api/v1/health but keeps this one working
so any existing callers (load balancers, uptime checks) don't break.
"""
from fastapi import APIRouter

from app.api.v1.health import health_check

router = APIRouter(tags=["health"])
router.add_api_route("/health", health_check, methods=["GET"])
