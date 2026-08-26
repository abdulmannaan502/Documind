"""Upload validation: allowed file types and size limits.

Framework-agnostic — raises plain domain exceptions from
app.ingestion.exceptions. The API layer translates those into HTTP
responses.
"""
from pathlib import PurePosixPath

from app.ingestion.exceptions import FileTooLargeError, UnsupportedFileTypeError

# Extension is the source of truth; content_type is checked against it
# when the client actually sends a specific one (many browsers/tools send
# "application/octet-stream" or omit it for less common types like .md).
ALLOWED_CONTENT_TYPES: dict[str, set[str]] = {
    "pdf": {"application/pdf"},
    "docx": {"application/vnd.openxmlformats-officedocument.wordprocessingml.document"},
    "txt": {"text/plain"},
    "md": {"text/markdown", "text/x-markdown", "text/plain"},
}

_GENERIC_CONTENT_TYPES = {"", "application/octet-stream", "binary/octet-stream"}


def sanitize_filename(original_filename: str) -> str:
    """Reduce a client-supplied filename to a bare, safe display name.

    Strips any directory components (so "../../etc/passwd" becomes
    "passwd") — the result is used for display only, never as a
    filesystem path.
    """
    name = PurePosixPath(original_filename.replace("\\", "/")).name.strip()
    name = name or "unnamed"
    return name[:255]


def extract_extension(original_filename: str) -> str:
    """Return the lowercase extension (no dot) of a filename, ignoring any path."""
    name = sanitize_filename(original_filename)
    suffix = PurePosixPath(name).suffix
    return suffix.lower().lstrip(".")


def validate_upload(*, original_filename: str, content_type: str | None, size_bytes: int, max_size_bytes: int) -> str:
    """Validate an upload and return its normalized extension.

    Raises UnsupportedFileTypeError or FileTooLargeError on failure.
    """
    extension = extract_extension(original_filename)
    allowed_types = ALLOWED_CONTENT_TYPES.get(extension)
    if allowed_types is None:
        raise UnsupportedFileTypeError(
            f"Unsupported file type: {extension or '(no extension)'!r}. "
            f"Supported types: {', '.join(sorted(ALLOWED_CONTENT_TYPES))}."
        )

    normalized_content_type = (content_type or "").split(";")[0].strip().lower()
    if normalized_content_type not in _GENERIC_CONTENT_TYPES and normalized_content_type not in allowed_types:
        raise UnsupportedFileTypeError(
            f"Content type {content_type!r} does not match expected type for .{extension} files."
        )

    if size_bytes <= 0:
        raise UnsupportedFileTypeError("Uploaded file is empty.")

    if size_bytes > max_size_bytes:
        raise FileTooLargeError(
            f"File size {size_bytes} bytes exceeds the maximum allowed size of {max_size_bytes} bytes."
        )

    return extension
