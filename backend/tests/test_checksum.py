"""Unit tests for checksum computation."""
import hashlib

from app.ingestion.checksum import compute_checksum


def test_checksum_matches_hashlib_sha256():
    content = b"hello world"
    assert compute_checksum(content) == hashlib.sha256(content).hexdigest()


def test_checksum_is_deterministic():
    content = b"some file bytes"
    assert compute_checksum(content) == compute_checksum(content)


def test_different_content_yields_different_checksum():
    assert compute_checksum(b"a") != compute_checksum(b"b")
