"""Document ingestion API: upload, list, retrieve, delete.

Thin by design — request/response translation only. All parsing,
chunking, storage, and persistence logic lives in
app.ingestion.service.IngestionService.
"""
import logging
import urllib.parse
import uuid

from fastapi import APIRouter, Depends, File, Query, Response, UploadFile, status
from fastapi.responses import StreamingResponse

from app.api.deps import get_current_active_user, get_indexing_service, get_ingestion_service
from app.core.errors import APIError
from app.indexing.service import IndexingService
from app.ingestion.exceptions import DocumentNotFoundError, FileTooLargeError, UnsupportedFileTypeError
from app.ingestion.service import IngestionService
from app.models.user import User
from app.schemas.document import DocumentListResponse, DocumentResponse
from app.services.vectorstore.exceptions import VectorStoreUnavailableError

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/documents", tags=["documents"])


@router.post("", response_model=DocumentResponse, status_code=status.HTTP_201_CREATED)
async def upload_document(
    response: Response,
    file: UploadFile = File(...),
    service: IngestionService = Depends(get_ingestion_service),
    current_user: User = Depends(get_current_active_user),
) -> DocumentResponse:
    content = await file.read()

    try:
        # owner_id always comes from the authenticated caller — never from
        # request body/query/headers, so a client can never upload on
        # another user's behalf (see tests/test_auth_ownership.py).
        document, is_duplicate = service.upload_document(
            original_filename=file.filename or "unnamed",
            content_type=file.content_type or "",
            content=content,
            owner_id=current_user.id,
        )
    except UnsupportedFileTypeError as exc:
        raise APIError(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, "UNSUPPORTED_FILE_TYPE", str(exc))
    except FileTooLargeError as exc:
        raise APIError(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, "FILE_TOO_LARGE", str(exc))

    if is_duplicate:
        # Nothing new was created — the existing document is returned as-is.
        response.status_code = status.HTTP_200_OK

    page_count = service.count_pages(document.id)
    chunk_count = service.count_chunks(document.id)
    return DocumentResponse.from_model(
        document, page_count=page_count, chunk_count=chunk_count, duplicate=is_duplicate
    )


@router.get("", response_model=DocumentListResponse)
def list_documents(
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    service: IngestionService = Depends(get_ingestion_service),
    current_user: User = Depends(get_current_active_user),
) -> DocumentListResponse:
    items, total = service.list_documents(limit=limit, offset=offset, owner_id=current_user.id)
    responses = [
        DocumentResponse.from_model(
            doc, page_count=service.count_pages(doc.id), chunk_count=service.count_chunks(doc.id)
        )
        for doc in items
    ]
    return DocumentListResponse(items=responses, total=total, limit=limit, offset=offset)


@router.get("/{document_id}", response_model=DocumentResponse)
def get_document(
    document_id: uuid.UUID,
    service: IngestionService = Depends(get_ingestion_service),
    current_user: User = Depends(get_current_active_user),
) -> DocumentResponse:
    try:
        document = service.get_document(document_id, owner_id=current_user.id)
    except DocumentNotFoundError as exc:
        # Same 404 for "doesn't exist" and "exists but belongs to someone
        # else" — see IngestionService.get_document's docstring for why.
        raise APIError(status.HTTP_404_NOT_FOUND, "DOCUMENT_NOT_FOUND", str(exc))

    return DocumentResponse.from_model(
        document, page_count=service.count_pages(document.id), chunk_count=service.count_chunks(document.id)
    )


@router.get("/{document_id}/download")
def download_document(
    document_id: uuid.UUID,
    service: IngestionService = Depends(get_ingestion_service),
    current_user: User = Depends(get_current_active_user),
) -> StreamingResponse:
    """Stream the original uploaded file back, for viewing (e.g. a PDF
    viewer) or download. Same ownership check as every other document
    endpoint — a document belonging to another user is never reachable
    here, and the response never reveals the internal storage key
    (`document.filename`), only the sanitized `original_filename`.

    Reads via `service.storage` (the same DocumentStorage instance the
    IngestionService dependency was already built with) rather than a
    second, independent `Depends(get_storage)` — the latter would bypass
    whatever storage instance a caller (e.g. a test fixture) wired into
    IngestionService specifically for this request.
    """
    try:
        document = service.get_document(document_id, owner_id=current_user.id)
    except DocumentNotFoundError as exc:
        raise APIError(status.HTTP_404_NOT_FOUND, "DOCUMENT_NOT_FOUND", str(exc))

    content = service.storage.read(document.filename)
    # ASCII-safe fallback plus an RFC 5987 filename* for non-ASCII names —
    # original_filename is already sanitized (no path components) but may
    # still contain characters unsafe for a raw Content-Disposition header.
    safe_name = document.original_filename.encode("ascii", "ignore").decode("ascii") or "document"
    quoted_name = urllib.parse.quote(document.original_filename)
    return StreamingResponse(
        iter([content]),
        media_type=document.content_type or "application/octet-stream",
        headers={
            "Content-Disposition": f'inline; filename="{safe_name}"; filename*=UTF-8\'\'{quoted_name}',
            "Content-Length": str(len(content)),
        },
    )


@router.delete("/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_document(
    document_id: uuid.UUID,
    service: IngestionService = Depends(get_ingestion_service),
    indexing_service: IndexingService = Depends(get_indexing_service),
    current_user: User = Depends(get_current_active_user),
) -> None:
    """Delete a document: its Qdrant vectors, then its DB records, then its stored file.

    Vector cleanup happens first and must succeed (or find nothing to
    clean up) before anything else is touched. If Qdrant is unreachable,
    the whole request fails and the document is left completely intact
    (DB row, file, and any vectors all still present) — safe to retry
    once Qdrant is back, and never a state where Postgres claims the
    document is gone while orphaned vectors remain in Qdrant.
    """
    try:
        service.get_document(document_id, owner_id=current_user.id)
    except DocumentNotFoundError as exc:
        raise APIError(status.HTTP_404_NOT_FOUND, "DOCUMENT_NOT_FOUND", str(exc))

    try:
        # document_id is already ownership-verified by get_document above —
        # no separate owner check needed for the vector cleanup step.
        indexing_service.delete_vectors_for_document(document_id)
    except VectorStoreUnavailableError as exc:
        raise APIError(status.HTTP_502_BAD_GATEWAY, "VECTOR_STORE_UNAVAILABLE", str(exc))

    service.delete_document(document_id, owner_id=current_user.id)
