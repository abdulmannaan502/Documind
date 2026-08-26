"""API v1: routers exposed under settings.API_V1_PREFIX (default /api/v1)."""
from fastapi import APIRouter

from app.api.v1 import ask, auth, documents, health, indexing, search

api_router = APIRouter()
api_router.include_router(health.router, tags=["health"])
api_router.include_router(auth.router)
api_router.include_router(documents.router)
api_router.include_router(indexing.router)
api_router.include_router(search.router)
api_router.include_router(ask.router)
