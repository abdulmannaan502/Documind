"""Unit tests for LocalDocumentStorage: save/read/delete and path-traversal safety."""
import pytest

from app.services.storage.local import LocalDocumentStorage, PathTraversalError


@pytest.fixture
def storage(tmp_path):
    return LocalDocumentStorage(tmp_path / "documents")


def test_save_returns_a_key_that_does_not_reveal_the_original_name(storage):
    key = storage.save(b"hello", extension="pdf")
    assert key.endswith(".pdf")
    assert "hello" not in key


def test_save_generates_unique_keys_for_repeated_saves(storage):
    key1 = storage.save(b"same content", extension="txt")
    key2 = storage.save(b"same content", extension="txt")
    assert key1 != key2


def test_round_trip_save_and_read(storage):
    content = b"the quick brown fox"
    key = storage.save(content, extension="txt")
    assert storage.read(key) == content


def test_delete_removes_the_file(storage):
    key = storage.save(b"to be deleted", extension="txt")
    storage.delete(key)
    with pytest.raises(FileNotFoundError):
        storage.read(key)


def test_delete_is_a_noop_for_a_missing_key(storage):
    storage.delete("does-not-exist.txt")  # must not raise


def test_creates_storage_root_if_missing(tmp_path):
    root = tmp_path / "nested" / "documents"
    assert not root.exists()
    LocalDocumentStorage(root)
    assert root.exists()


@pytest.mark.parametrize(
    "malicious_key",
    [
        "../../../etc/passwd",
        "..\\..\\windows\\system32\\config",
        "/etc/passwd",
        "subdir/../../outside.txt",
    ],
)
def test_path_traversal_is_rejected_on_read(storage, malicious_key):
    with pytest.raises((PathTraversalError, FileNotFoundError, ValueError)):
        storage.read(malicious_key)


def test_path_traversal_cannot_escape_root_on_read(tmp_path, storage):
    secret = tmp_path / "secret.txt"
    secret.write_bytes(b"top secret")

    with pytest.raises(PathTraversalError):
        storage.read("../secret.txt")


def test_unsafe_extension_is_rejected(storage):
    with pytest.raises(ValueError):
        storage.save(b"x", extension="../../etc/passwd")
