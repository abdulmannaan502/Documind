"""PDF parsing via PyMuPDF. Text extraction only — no OCR in this phase."""
import fitz  # PyMuPDF

from app.ingestion.parsers.base import ParsedDocument, TextBlock


class PDFParser:
    def parse(self, content: bytes) -> ParsedDocument:
        blocks: list[TextBlock] = []
        with fitz.open(stream=content, filetype="pdf") as pdf:
            for index, page in enumerate(pdf):
                text = page.get_text().strip()
                # A page with no extractable text (e.g. a scanned image)
                # still gets a block — with empty text — so the page's
                # existence is recorded rather than silently dropped.
                blocks.append(TextBlock(page_number=index + 1, text=text))
        return ParsedDocument(blocks=blocks)
