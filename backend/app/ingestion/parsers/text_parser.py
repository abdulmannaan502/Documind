"""Plain text parsing. No real page or section concept — the whole file
is one logical page, split into paragraphs on blank lines so the chunker
can still respect paragraph boundaries.
"""
import re

from app.ingestion.parsers.base import ParsedDocument, TextBlock

_LOGICAL_PAGE_NUMBER = 1
_PARAGRAPH_SPLIT = re.compile(r"\n\s*\n")


class TextParser:
    def parse(self, content: bytes) -> ParsedDocument:
        text = content.decode("utf-8", errors="replace")
        paragraphs = [p.strip() for p in _PARAGRAPH_SPLIT.split(text) if p.strip()]

        blocks = [TextBlock(page_number=_LOGICAL_PAGE_NUMBER, text=p) for p in paragraphs]
        return ParsedDocument(blocks=blocks)
