"""Selects a DocumentParser implementation by file extension."""
from app.ingestion.exceptions import UnsupportedFileTypeError
from app.ingestion.parsers.base import DocumentParser
from app.ingestion.parsers.docx_parser import DOCXParser
from app.ingestion.parsers.markdown_parser import MarkdownParser
from app.ingestion.parsers.pdf_parser import PDFParser
from app.ingestion.parsers.text_parser import TextParser

_PARSERS: dict[str, type] = {
    "pdf": PDFParser,
    "docx": DOCXParser,
    "txt": TextParser,
    "md": MarkdownParser,
}


def get_parser(extension: str) -> DocumentParser:
    ext = extension.lower().lstrip(".")
    parser_cls = _PARSERS.get(ext)
    if parser_cls is None:
        raise UnsupportedFileTypeError(f"No parser available for extension: {extension!r}")
    return parser_cls()
