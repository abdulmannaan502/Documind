"""Unit tests for upload validation (extension/content-type/size) and filename sanitization."""
import pytest

from app.ingestion.exceptions import FileTooLargeError, UnsupportedFileTypeError
from app.ingestion.validation import extract_extension, sanitize_filename, validate_upload

ONE_MB = 1024 * 1024


def test_accepts_valid_pdf():
    ext = validate_upload(
        original_filename="report.pdf", content_type="application/pdf", size_bytes=1000, max_size_bytes=ONE_MB
    )
    assert ext == "pdf"


def test_accepts_valid_docx():
    ext = validate_upload(
        original_filename="report.docx",
        content_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        size_bytes=1000,
        max_size_bytes=ONE_MB,
    )
    assert ext == "docx"


def test_accepts_generic_octet_stream_content_type():
    ext = validate_upload(
        original_filename="notes.md", content_type="application/octet-stream", size_bytes=100, max_size_bytes=ONE_MB
    )
    assert ext == "md"


def test_rejects_unsupported_extension():
    with pytest.raises(UnsupportedFileTypeError):
        validate_upload(
            original_filename="malware.exe", content_type="application/octet-stream", size_bytes=100, max_size_bytes=ONE_MB
        )


def test_rejects_mismatched_content_type():
    with pytest.raises(UnsupportedFileTypeError):
        validate_upload(
            original_filename="report.pdf", content_type="image/png", size_bytes=100, max_size_bytes=ONE_MB
        )


def test_rejects_empty_file():
    with pytest.raises(UnsupportedFileTypeError):
        validate_upload(
            original_filename="empty.txt", content_type="text/plain", size_bytes=0, max_size_bytes=ONE_MB
        )


def test_rejects_oversized_file():
    with pytest.raises(FileTooLargeError):
        validate_upload(
            original_filename="huge.pdf",
            content_type="application/pdf",
            size_bytes=ONE_MB + 1,
            max_size_bytes=ONE_MB,
        )


def test_extract_extension_ignores_path_traversal_components():
    assert extract_extension("../../etc/passwd.txt") == "txt"
    assert extract_extension("..\\..\\windows\\evil.pdf") == "pdf"


def test_sanitize_filename_strips_directories():
    assert sanitize_filename("../../etc/passwd") == "passwd"
    assert sanitize_filename("C:\\Users\\me\\report.pdf") == "report.pdf"


def test_sanitize_filename_handles_empty_input():
    assert sanitize_filename("") == "unnamed"
