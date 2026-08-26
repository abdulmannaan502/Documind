"""Vector indexing API: explicit, synchronous indexing of a document's chunks.

Thin by design — all embedding/upsert/state-tracking logic lives in
app.indexing.service.IndexingService.
"""
import logging
import uuid

from fastapi import APIRouter, Depends, status

from app.api.deps import get_current_active_user, get_indexing_service
from app.core.errors import APIError
from app.indexing.exceptions import DocumentNotIndexableError
from app.indexing.service import IndexingService
from app.ingestion.exceptions import DocumentNotFoundError
from app.models.user import User
from app.schemas.indexing import IndexResponse, IndexStatusResponse
from app.services.vectorstore.exceptions import VectorStoreUnavailableError

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/documents", tags=["indexing"])


@router.post("/{document_id}/index", response_model=IndexResponse, status_code=status.HTTP_200_OK)
def index_document(
    document_id: uuid.UUID,
    service: IndexingService = Depends(get_indexing_service),
    current_user: User = Depends(get_current_active_user),
) -> IndexResponse:
    try:
        result = service.index_document(document_id, owner_id=current_user.id)
    except DocumentNotFoundError as exc:
        raise APIError(status.HTTP_404_NOT_FOUND, "DOCUMENT_NOT_FOUND", str(exc))
    except DocumentNotIndexableError as exc:
        raise APIError(status.HTTP_409_CONFLICT, "DOCUMENT_NOT_INDEXABLE", str(exc))
    # EmbeddingModelLoadError is not caught here — it can only be raised
    # while FastAPI resolves the `service` dependency itself, before this
    # function body runs. See register_service_unavailable_handler in main.py.
    except VectorStoreUnavailableError as exc:
        raise APIError(status.HTTP_502_BAD_GATEWAY, "VECTOR_STORE_UNAVAILABLE", str(exc))

    return IndexResponse.from_result(result)


@router.get("/{document_id}/index-status", response_model=IndexStatusResponse)
def get_index_status(
    document_id: uuid.UUID,
    service: IndexingService = Depends(get_indexing_service),
    current_user: User = Depends(get_current_active_user),
) -> IndexStatusResponse:
    try:
        result = service.get_index_status(document_id, owner_id=current_user.id)
    except DocumentNotFoundError as exc:
        raise APIError(status.HTTP_404_NOT_FOUND, "DOCUMENT_NOT_FOUND", str(exc))

    return IndexStatusResponse.from_status(result)
