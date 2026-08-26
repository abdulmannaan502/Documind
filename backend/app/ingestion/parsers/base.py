"""Shared parser types.

A parser reduces a document to an ordered list of ``TextBlock``s — small
enough units (a PDF page, a DOCX paragraph, ...) that the chunker can
later regroup and split without losing track of which page/section each
piece of text came from.
"""
from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class TextBlock:
    """One unit of extracted text plus the structural context it came from."""

    page_number: int
    text: str
    section: str | None = None


@dataclass(frozen=True)
class ParsedDocument:
    blocks: list[TextBlock]


class DocumentParser(Protocol):
    def parse(self, content: bytes) -> ParsedDocument:
        """Extract text blocks from raw file bytes."""
