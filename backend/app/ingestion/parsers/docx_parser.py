"""DOCX parsing via python-docx.

python-docx has no concept of page boundaries (Word computes those at
render time), so the whole document is one logical page. Heading
paragraphs ("Heading 1", "Heading 2", ...) update the current section
label for the paragraphs that follow, rather than being emitted as
content themselves.
"""
import io

import docx

from app.ingestion.parsers.base import ParsedDocument, TextBlock

_LOGICAL_PAGE_NUMBER = 1


class DOCXParser:
    def parse(self, content: bytes) -> ParsedDocument:
        document = docx.Document(io.BytesIO(content))

        blocks: list[TextBlock] = []
        current_section: str | None = None

        for paragraph in document.paragraphs:
            text = paragraph.text.strip()
            if not text:
                continue

            if paragraph.style is not None and paragraph.style.name.startswith("Heading"):
                current_section = text
                continue

            blocks.append(TextBlock(page_number=_LOGICAL_PAGE_NUMBER, text=text, section=current_section))

        return ParsedDocument(blocks=blocks)
