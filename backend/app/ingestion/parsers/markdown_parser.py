"""Markdown parsing — standard library only, no AST/rendering package.

Only what's needed for citation-friendly chunking: ATX headings (# ... to
######) become section labels for the paragraphs underneath them, on a
single logical page. This is intentionally not a full Markdown parser —
it does not strip inline formatting, tables, code fences, etc.
"""
import re

from app.ingestion.parsers.base import ParsedDocument, TextBlock

_LOGICAL_PAGE_NUMBER = 1
_HEADING = re.compile(r"^(#{1,6})\s+(.*)$")


class MarkdownParser:
    def parse(self, content: bytes) -> ParsedDocument:
        text = content.decode("utf-8", errors="replace")

        blocks: list[TextBlock] = []
        current_section: str | None = None
        buffer: list[str] = []

        def flush() -> None:
            paragraph = "\n".join(buffer).strip()
            if paragraph:
                blocks.append(TextBlock(page_number=_LOGICAL_PAGE_NUMBER, text=paragraph, section=current_section))
            buffer.clear()

        for line in text.splitlines():
            heading_match = _HEADING.match(line.strip())
            if heading_match:
                flush()
                current_section = heading_match.group(2).strip()
                continue

            if not line.strip():
                flush()
                continue

            buffer.append(line)

        flush()
        return ParsedDocument(blocks=blocks)
