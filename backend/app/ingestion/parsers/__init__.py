"""Document parsers: turn raw file bytes into structured TextBlocks.

Parsers know nothing about FastAPI, SQLAlchemy, or chunking — they only
extract text and light structural hints (page number, section).
"""
from app.ingestion.parsers.base import DocumentParser, ParsedDocument, TextBlock
from app.ingestion.parsers.factory import get_parser

__all__ = ["DocumentParser", "ParsedDocument", "TextBlock", "get_parser"]
