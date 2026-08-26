"""DocuMind FastAPI application entrypoint."""
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import health as legacy_health
from app.api.v1 import api_router as api_v1_router
from app.core.config import Settings, get_settings
from app.core.errors import register_exception_handlers, register_service_unavailable_handler
from app.core.logging import configure_logging
from app.core.middleware import RequestLoggingMiddleware
from app.core.security_headers import SecurityHeadersMiddleware
from app.db.database import dispose_engine
from app.embedding.exceptions import EmbeddingModelLoadError

settings = get_settings()

configure_logging()
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("Starting %s (env=%s)", settings.APP_NAME, settings.APP_ENV)
    yield
    logger.info("Shutting down %s", settings.APP_NAME)
    dispose_engine()


def docs_enabled(settings: Settings) -> bool:
    """Interactive API docs (Swagger UI / ReDoc) expose the full request/
    response schema and are a minor information-disclosure/attack-surface
    concern in production — keep them available for every environment
    except production, unless DEBUG is explicitly turned on there too."""
    return settings.APP_ENV != "production" or settings.DEBUG


_expose_docs = docs_enabled(settings)

app = FastAPI(
    title=settings.APP_NAME,
    description="Enterprise document intelligence & retrieval-augmented generation platform.",
    version="0.1.0",
    docs_url="/docs" if _expose_docs else None,
    redoc_url="/redoc" if _expose_docs else None,
    openapi_url="/openapi.json" if _expose_docs else None,
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.add_middleware(RequestLoggingMiddleware)
app.add_middleware(SecurityHeadersMiddleware)

register_exception_handlers(app)
# EmbeddingModelLoadError can be raised while FastAPI resolves the
# get_embedding_provider dependency, before a route's own try/except ever
# runs — only an app-wide handler can turn that into a clean 503.
register_service_unavailable_handler(app, EmbeddingModelLoadError, "EMBEDDING_MODEL_UNAVAILABLE")

app.include_router(api_v1_router, prefix=settings.API_V1_PREFIX)
app.include_router(legacy_health.router)


@app.get("/")
def root() -> dict:
    return {"service": settings.APP_NAME, "status": "running"}
