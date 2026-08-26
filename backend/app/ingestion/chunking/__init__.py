"""Structure-aware recursive chunking. Independent of parsers, the API, and the database."""
from app.ingestion.chunking.chunker import Chunk, RecursiveChunker

__all__ = ["Chunk", "RecursiveChunker"]
