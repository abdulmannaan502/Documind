"""Storage interface.

Deliberately narrow (save / read / delete) so a future S3-backed
implementation is a drop-in replacement — nothing above this layer
(the ingestion service, the API) should need to change.
"""
from abc import ABC, abstractmethod


class DocumentStorage(ABC):
    @abstractmethod
    def save(self, content: bytes, *, extension: str) -> str:
        """Persist ``content`` and return an opaque storage key.

        The key is generated internally — callers must never pass a
        user-supplied filename or path here.
        """

    @abstractmethod
    def read(self, storage_key: str) -> bytes:
        """Return the raw bytes for a previously saved storage key."""

    @abstractmethod
    def delete(self, storage_key: str) -> None:
        """Remove the stored content. Silently no-ops if already gone."""
