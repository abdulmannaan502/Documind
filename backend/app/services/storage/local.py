"""Local filesystem implementation of DocumentStorage.

Every stored file gets a freshly generated, random name — the caller's
filename is never used to build a path. As defense in depth (in case a
bug ever hands this class an unexpected key), every resolved path is
checked to still live under ``root_dir`` before touching the filesystem.
"""
import re
import uuid
from pathlib import Path

from app.services.storage.base import DocumentStorage

_SAFE_EXTENSION = re.compile(r"^[a-zA-Z0-9]{1,10}$")


class PathTraversalError(ValueError):
    """Raised when a storage key would resolve outside the storage root."""


class LocalDocumentStorage(DocumentStorage):
    def __init__(self, root_dir: str | Path) -> None:
        self.root_dir = Path(root_dir).resolve()
        self.root_dir.mkdir(parents=True, exist_ok=True)

    def save(self, content: bytes, *, extension: str) -> str:
        ext = extension.lower().lstrip(".")
        if not _SAFE_EXTENSION.match(ext):
            raise ValueError(f"Refusing to store file with unsafe extension: {extension!r}")

        storage_key = f"{uuid.uuid4().hex}.{ext}"
        path = self._resolve(storage_key)
        path.write_bytes(content)
        return storage_key

    def read(self, storage_key: str) -> bytes:
        return self._resolve(storage_key).read_bytes()

    def delete(self, storage_key: str) -> None:
        path = self._resolve(storage_key)
        path.unlink(missing_ok=True)

    def _resolve(self, storage_key: str) -> Path:
        # normalize first so "..%2F..%2Fetc" style tricks that survive
        # decoding still get caught by the containment check below.
        candidate = (self.root_dir / storage_key).resolve()
        if candidate != self.root_dir and self.root_dir not in candidate.parents:
            raise PathTraversalError(f"Storage key resolves outside the storage root: {storage_key!r}")
        return candidate
