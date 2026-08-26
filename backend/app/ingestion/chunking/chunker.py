"""Recursive, structure-aware text chunker.

Strategy
--------
1. Group the parser's TextBlocks into segments — consecutive blocks that
   share the same (page_number, section) are joined together; a change in
   either is always a hard chunk boundary, so a chunk never blends text
   from two different pages or sections.
2. Within a segment, split recursively on a priority list of separators
   ("\\n\\n" paragraph breaks, then "\\n" lines, then sentence ends, then
   plain spaces), greedily packing pieces back together up to
   ``chunk_size`` characters. A unit that's still too big on its own is
   recursed into with the next, finer separator. Only if no separator can
   divide a unit at all (e.g. one giant unbroken token) does it fall back
   to a hard character-count split — the one case where a word could be
   cut.
3. Adjacent chunks within a segment overlap by ``chunk_overlap``
   characters, snapped back to the nearest word boundary.
4. Trailing pieces smaller than a minimum size are merged into the
   previous chunk (within the same segment) rather than left standalone.

This is deliberately not tuned/evaluated yet — just a solid, testable
default per Phase 2's scope.
"""
from dataclasses import dataclass

from app.ingestion.parsers.base import TextBlock

_SEPARATORS = ["\n\n", "\n", ". ", " "]
_MIN_CHUNK_CHARS = 40


@dataclass(frozen=True)
class Chunk:
    text: str
    page_number: int
    section: str | None
    chunk_index: int


class RecursiveChunker:
    def __init__(self, chunk_size: int, chunk_overlap: int, min_chunk_chars: int = _MIN_CHUNK_CHARS) -> None:
        if chunk_size <= 0:
            raise ValueError("chunk_size must be positive")
        if chunk_overlap < 0 or chunk_overlap >= chunk_size:
            raise ValueError("chunk_overlap must be >= 0 and less than chunk_size")
        self.chunk_size = chunk_size
        self.chunk_overlap = chunk_overlap
        self.min_chunk_chars = min_chunk_chars

    def chunk_blocks(self, blocks: list[TextBlock]) -> list[Chunk]:
        chunks: list[Chunk] = []
        index = 0
        for page_number, section, segment_text in self._group_segments(blocks):
            pieces = self._merge_tiny(self._split(segment_text, _SEPARATORS))
            for piece in pieces:
                piece = piece.strip()
                if not piece:
                    continue
                chunks.append(Chunk(text=piece, page_number=page_number, section=section, chunk_index=index))
                index += 1
        return chunks

    @staticmethod
    def _group_segments(blocks: list[TextBlock]) -> list[tuple[int, str | None, str]]:
        segments: list[tuple[int, str | None, str]] = []
        current_key: tuple[int, str | None] | None = None
        current_texts: list[str] = []

        for block in blocks:
            if not block.text.strip():
                continue
            key = (block.page_number, block.section)
            if key != current_key:
                if current_key is not None and current_texts:
                    segments.append((*current_key, "\n\n".join(current_texts)))
                current_key = key
                current_texts = [block.text]
            else:
                current_texts.append(block.text)

        if current_key is not None and current_texts:
            segments.append((*current_key, "\n\n".join(current_texts)))
        return segments

    def _split(self, text: str, separators: list[str]) -> list[str]:
        text = text.strip()
        if not text:
            return []
        if len(text) <= self.chunk_size:
            return [text]
        if not separators:
            return self._hard_split(text)

        sep, *rest = separators
        parts = [p for p in text.split(sep) if p.strip()]
        if len(parts) <= 1:
            return self._split(text, rest)

        return self._pack(parts, sep, rest)

    def _pack(self, parts: list[str], sep: str, rest_separators: list[str]) -> list[str]:
        chunks: list[str] = []
        buffer = ""

        for part in parts:
            if len(part) > self.chunk_size:
                if buffer:
                    chunks.append(buffer)
                    buffer = ""
                chunks.extend(self._split(part, rest_separators))
                continue

            candidate = f"{buffer}{sep}{part}" if buffer else part
            if len(candidate) <= self.chunk_size:
                buffer = candidate
            else:
                if buffer:
                    chunks.append(buffer)
                overlap = self._overlap_tail(buffer)
                buffer = f"{overlap}{sep}{part}" if overlap else part

        if buffer:
            chunks.append(buffer)
        return chunks

    def _overlap_tail(self, text: str) -> str:
        if self.chunk_overlap <= 0 or not text:
            return ""

        cut_point = max(len(text) - self.chunk_overlap, 0)
        # If the cut point lands inside a word, back it up to that word's
        # start — never begin the overlap mid-word.
        if cut_point > 0 and text[cut_point - 1] != " ":
            preceding_space = text.rfind(" ", 0, cut_point)
            cut_point = preceding_space + 1 if preceding_space != -1 else 0
        return text[cut_point:].strip()

    def _hard_split(self, text: str) -> list[str]:
        chunks: list[str] = []
        start = 0
        length = len(text)
        while start < length:
            end = min(start + self.chunk_size, length)
            if end < length:
                space = text.rfind(" ", start, end)
                if space > start:
                    end = space
            piece = text[start:end].strip()
            if piece:
                chunks.append(piece)
            next_start = end - self.chunk_overlap
            start = next_start if next_start > start else end
        return chunks

    def _merge_tiny(self, pieces: list[str]) -> list[str]:
        if len(pieces) <= 1:
            return pieces

        merged: list[str] = [pieces[0]]
        for piece in pieces[1:]:
            if len(piece) < self.min_chunk_chars:
                candidate = f"{merged[-1]}\n\n{piece}"
                if len(candidate) <= self.chunk_size * 1.25:
                    merged[-1] = candidate
                    continue
            merged.append(piece)
        return merged
